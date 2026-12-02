-- Схема бронирования и транзакционные операции для серверного приложения.
create table public.club_bookings (
    booking_id uuid primary key,
    hall text not null check (hall in ('vip', 'general')),
    tariff text not null check (tariff in ('hourly', 'night', 'day', 'morning')),
    computers integer not null check (
        computers between 1 and case when hall = 'vip' then 10 else 20 end
    ),
    start_at timestamptz not null,
    end_at timestamptz not null check (end_at > start_at),
    is_returning boolean not null,
    has_steam boolean not null,
    total integer not null check (total > 0),
    created_at timestamptz not null default now(),
    cancelled_at timestamptz
);

create index club_bookings_active_hall_start
    on public.club_bookings (hall, start_at) where cancelled_at is null;

alter table public.club_bookings enable row level security;
revoke all on public.club_bookings from public, anon, authenticated, service_role;
grant select, insert, update on public.club_bookings to service_role;

create function public.club_booking_action(p_action text, p_id uuid, p_booking jsonb)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
    v_hall text := p_booking->>'hall';
    v_start timestamptz := (p_booking->>'start_at')::timestamptz;
    v_end timestamptz := (p_booking->>'end_at')::timestamptz;
    v_requested integer := (p_booking->>'computers')::integer;
    v_capacity integer;
    v_free integer;
    v_existing public.club_bookings%rowtype;
begin
    if p_action = 'cancel' then
        select * into v_existing from public.club_bookings where booking_id = p_id for update;
        if not found then
            return jsonb_build_object('status', 'not_found');
        elsif v_existing.cancelled_at is not null then
            return jsonb_build_object('status', 'cancelled');
        elsif v_existing.start_at - clock_timestamp() < interval '2 hours' then
            return jsonb_build_object('status', 'too_late');
        end if;
        update public.club_bookings set cancelled_at = clock_timestamp() where booking_id = p_id;
        return jsonb_build_object('status', 'cancelled');
    end if;

    if p_action not in ('availability', 'confirm') or p_action is null
        or v_hall is null or v_hall not in ('vip', 'general')
        or v_start is null or v_end is null or v_end <= v_start
        or v_requested is null or v_requested < 1 then
        raise exception 'Invalid booking parameters';
    end if;

    if p_action = 'confirm' then
        if p_id is null then
            raise exception 'Booking ID required';
        end if;
        -- Один зал — одна транзакция записи. Это исключает двойное бронирование.
        perform pg_advisory_xact_lock(47110, case when v_hall = 'vip' then 1 else 2 end);
        select * into v_existing from public.club_bookings where booking_id = p_id;
        if found then
            return jsonb_build_object('status',
                case when v_existing.cancelled_at is null then 'confirmed' else 'cancelled' end);
        end if;
    end if;

    if v_start <= clock_timestamp() then
        return jsonb_build_object('status', 'past_start');
    end if;

    v_capacity := case when v_hall = 'vip' then 10 else 20 end;
    -- Пиковую занятость достаточно проверить в начале интервала и при каждом новом визите.
    with intersecting_bookings as (
        select start_at, end_at, computers from public.club_bookings
        where hall = v_hall and cancelled_at is null and start_at < v_end and end_at > v_start
    ), checkpoints as (
        select v_start as at_time
        union
        select start_at from intersecting_bookings where start_at > v_start
    ), occupied as (
        select sum(b.computers) as total from checkpoints c
        left join intersecting_bookings b on b.start_at <= c.at_time and b.end_at > c.at_time
        group by c.at_time
    )
    select v_capacity - coalesce(max(total), 0) into v_free from occupied;

    if p_action = 'availability' or v_requested > v_free then
        return jsonb_build_object(
            'status', case when v_requested <= v_free then 'available' else 'unavailable' end,
            'free', v_free
        );
    end if;

    insert into public.club_bookings
        (booking_id, hall, tariff, computers, start_at, end_at, is_returning, has_steam, total)
    values
        (p_id, v_hall, p_booking->>'tariff', v_requested, v_start, v_end,
         (p_booking->>'returning')::boolean, (p_booking->>'has_steam')::boolean,
         (p_booking->>'total')::integer);
    return jsonb_build_object('status', 'confirmed');
end;
$$;

revoke all on function public.club_booking_action(text, uuid, jsonb)
    from public, anon, authenticated;
grant execute on function public.club_booking_action(text, uuid, jsonb) to service_role;

-- Задайте пароль роли отдельно и сохраните строку подключения в окружении.
create role club_booking_runtime nologin;
grant usage on schema public to club_booking_runtime;
grant select, insert, update on public.club_bookings to club_booking_runtime;
grant execute on function public.club_booking_action(text, uuid, jsonb) to club_booking_runtime;
create policy club_booking_runtime_access on public.club_bookings
    for all to club_booking_runtime using (true) with check (true);
