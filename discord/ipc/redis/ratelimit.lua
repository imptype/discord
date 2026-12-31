#!lua name=discord_ratelimit

--[[
  ratelimit.lua
  -------------
  Holds Redis calls as functions (so there's only 1 roundtrip).

  Disclaimer: This file was AI assisted, see `AI_DISCLOSURE.md` for an explanation).

  Available functions:
  - ratelimit_enter: before request, try acquire, returns if we can or not, considers global too
  - ratelimit_exit: after request, update headers, lets redis tell other waiters to move on too

  A 429 ("block") makes the bucket forget its limit, so the first caller after it probes.
  Leases: a caller says how many requests are queued (ARGV 5, 6) and may be charged that many slots at once.
--]]

--[[ Constants ]]--

local TTL = 3600000 -- ms, bucket hash and queue
local HASH_TTL = 86400000 -- ms, the route -> bucket hash string
local GRACE = 30000 -- ms a waiter counts as alive after it was told to wait
local PROBE_TTL = 30000 -- ms the probe lease lasts when the limit is unknown
local GRANT_TTL = 30000 -- ms a one_shot grant nobody picked up is kept
local GLOBAL_LEASE_MS = 200 -- ms a global slot booked ahead may be used

--[[ The Module ]]--

-- returns {wait ms, ticket, bucket slots charged, their ms, extra global slots, their ms}, wait 0 = go
-- KEYS: [1] bucket hash, [2] queue, [3] global sends, [4] global block ([3], [4] left out without an Authorization or with a global slot booked ahead)
-- ARGV: [1] ticket (0 = none), [2] global limit, [3] global member, [4] 1 = bucket / 0 = global only, [5] bucket slots wanted, [6] global slots wanted
redis.register_function('ratelimit_enter', function(KEYS, ARGV)
  local time = redis.call('TIME')
  local now = time[1] * 1000 + math.floor(time[2] / 1000)
  local key, queue = KEYS[1], KEYS[2]
  local ticket = tonumber(ARGV[1]) or 0
  local use_global = KEYS[3] ~= nil
  local use_bucket = ARGV[4] ~= '0'
  local want = tonumber(ARGV[5]) or 1
  local global_want = tonumber(ARGV[6]) or 1

  local v = redis.call('HMGET', key, 'limit', 'remaining', 'reset_at', 'window', 'blocked_until', 'one_shot', 'probe_id')
  local limit, remaining = tonumber(v[1]), tonumber(v[2]) or 0
  local reset_at, window = tonumber(v[3]) or 0, tonumber(v[4]) or 0
  local blocked_until = tonumber(v[5]) or 0
  local one_shot, probe_id = v[6] == '1', v[7] -- probe_id is false after its ttl

  local function reply(wait, id, granted, lease_ms, extras) -- always 6 values
    extras = extras or 0
    return {wait, id, granted or 1, lease_ms or 0, extras, extras > 0 and GLOBAL_LEASE_MS or 0}
  end

  local function touch()
    redis.call('PEXPIRE', key, TTL)
    redis.call('PEXPIRE', queue, TTL)
  end

  local function book_global(count) -- returns ms to wait (0 = booked) and extra slots booked ahead, writes so only call it right before a grant
    if not use_global then
      return 0, 0
    end
    local blocked = redis.call('PTTL', KEYS[4])
    if blocked > 0 then
      return blocked, 0
    end
    redis.call('ZREMRANGEBYSCORE', KEYS[3], '-inf', now - 1000)
    local free = tonumber(ARGV[2]) - redis.call('ZCARD', KEYS[3])
    if free > 0 then
      redis.call('ZADD', KEYS[3], now, ARGV[3])
      local extras = math.min(math.max(count - 1, 0), free - 1)
      for i = 1, extras do -- stamped ahead so a send up to GLOBAL_LEASE_MS late still counts
        redis.call('ZADD', KEYS[3], now + GLOBAL_LEASE_MS, ARGV[3] .. ':' .. i)
      end
      redis.call('PEXPIRE', KEYS[3], 1000 + GLOBAL_LEASE_MS)
      return 0, extras
    end
    local oldest = redis.call('ZRANGE', KEYS[3], 0, 0, 'WITHSCORES')
    return math.max(tonumber(oldest[2]) + 1000 - now, 1), 0
  end

  local function cap_of() -- slots in a fresh window
    return math.max(limit, 1)
  end

  local function enter() -- joins the queue (assigns a ticket if none), returns the 0 based position
    if ticket == 0 then
      ticket = redis.call('HINCRBY', key, 'seq', 1)
    end
    redis.call('ZADD', queue, 'NX', ticket, ticket) -- score is the ticket, so a returning caller gets its old place
    return redis.call('ZRANK', queue, ticket)
  end

  local function stay(wait) -- tells the caller to wait, it counts as alive for wait + GRACE
    redis.call('HSETEX', key, 'PXAT', now + wait + GRACE, 'FIELDS', 1, 'w' .. ticket, 1)
    touch()
    return reply(wait, ticket)
  end

  local function leave()
    if ticket ~= 0 then
      redis.call('ZREM', queue, ticket)
      redis.call('HDEL', key, 'w' .. ticket)
    end
  end

  local function prune() -- drops waiters that stopped asking
    for _, member in ipairs(redis.call('ZRANGE', queue, 0, -1)) do
      if redis.call('HEXISTS', key, 'w' .. member) == 0 then
        redis.call('ZREM', queue, member)
      end
    end
  end

  -- a release granted us a slot while we slept (and its message didn't reach us), already charged
  if ticket ~= 0 and redis.call('HEXISTS', key, 'g' .. ticket) == 1 then
    local wait = book_global(1)
    if wait > 0 then
      touch()
      return reply(wait, ticket) -- keep the grant, come back for the global slot
    end
    redis.call('HDEL', key, 'g' .. ticket)
    touch()
    return reply(0, 0)
  end

  -- only the global throughput counts (also for a caller with a slot charged ahead)
  if not use_bucket then
    local wait, extras = book_global(global_want)
    return reply(wait, 0, 1, 0, extras)
  end

  if one_shot then
    leave()
    local wait, extras = book_global(global_want)
    return reply(wait, 0, 1, 0, extras)
  end

  -- a 429 is running, everyone queues behind it
  if blocked_until > now then
    prune()
    enter()
    return stay(math.max(blocked_until - now, 1))
  end

  -- limit unknown: one caller holds the probe lease, the rest wait for its report
  if not limit then
    if probe_id and tonumber(probe_id) ~= ticket then
      prune()
      enter()
      local left = redis.call('HPTTL', key, 'FIELDS', 1, 'probe_id')[1]
      return stay(left > 0 and left or 1000)
    end
    local wait = book_global(1)
    if wait > 0 then
      return reply(wait, ticket)
    end
    leave()
    if ticket == 0 then
      ticket = redis.call('HINCRBY', key, 'seq', 1)
    end
    redis.call('HSETEX', key, 'PX', PROBE_TTL, 'FIELDS', 1, 'probe_id', ticket) -- holder keeps its ticket, its release frees the lease
    touch()
    return reply(0, ticket)
  end

  if now >= reset_at then -- window ended, start a new one
    remaining = cap_of()
    reset_at = now + window
    redis.call('HSET', key, 'remaining', remaining, 'reset_at', reset_at)
  end

  prune()
  local r
  if ticket ~= 0 then
    r = enter() -- back to its place
  else
    r = redis.call('ZCARD', queue) -- where it would stand if it had to wait
  end
  if r < remaining then -- enough for everyone ahead and us
    local wait, extras = book_global(global_want) -- the bucket is only charged if the global slot is free too
    if wait > 0 then
      if ticket == 0 then
        enter()
      end
      return stay(wait)
    end
    local slots = 1
    if ticket == 0 and r == 0 then -- nobody ahead, so charge for the requests behind too. A caller that waited only takes its own
      slots = math.max(math.min(want, remaining), 1)
    end
    leave()
    redis.call('HSET', key, 'remaining', remaining - slots)
    touch()
    return reply(0, 0, slots, reset_at - now, extras) -- extra slots are good until the window ends
  end
  if ticket == 0 then
    enter() -- r doesn't change, it was our place all along
  end
  return stay(math.max(reset_at + math.floor((r - remaining) / cap_of()) * window - now, 1))
end)

-- applies what a request learned (hash, bucket, block, global, one_shot, release), publishes it as one batch, then grants freed slots to the queue
-- KEYS: every key the messages touch, no duplicates
-- ARGV: [1] json [[kind, value, key index, queue index, bucket key], ...] (1 based into KEYS), [2] pubsub payload, [3] sharded channel, [4] origin id, [5] wire version, [6] auth_id
redis.register_function('ratelimit_exit', function(KEYS, ARGV)
  local time = redis.call('TIME')
  local now = time[1] * 1000 + math.floor(time[2] / 1000)
  local messages = cjson.decode(ARGV[1])

  local function apply(kind, value, key, queue)
    if kind == 'hash' then
      redis.call('SET', key, value, 'PX', HASH_TTL)

    elseif kind == 'global' then -- value = retry_after seconds
      local ms = math.max(math.ceil(value * 1000), 1)
      if ms > redis.call('PTTL', key) then -- never shorten a block
        redis.call('SET', key, 1, 'PX', ms)
      end

    elseif kind == 'one_shot' then
      redis.call('HSET', key, 'one_shot', 1)
      redis.call('HDEL', key, 'probe_id')
      redis.call('PEXPIRE', key, TTL)

    elseif kind == 'drop' then -- bucket moved off its route:major key, the ttl cleans up if another process recreates it
      redis.call('DEL', key, queue)

    elseif kind == 'release' then -- value = {ticket or 0, refunded}, refunded is a bool for 1 slot or a count (a lease given back, ticket 0)
      local id = value[1]
      local refund = value[2] == true and 1 or (tonumber(value[2]) or 0)
      if id ~= 0 then
        redis.call('ZREM', queue, id) -- everyone behind moves up
        redis.call('HDEL', key, 'w' .. id)
        if redis.call('HDEL', key, 'g' .. id) == 1 then -- was granted a slot it never used
          refund = math.max(refund, 1)
        end
        if redis.call('HGET', key, 'probe_id') == tostring(id) then -- frees the probe lease
          redis.call('HDEL', key, 'probe_id')
        end
      end
      if refund > 0 then -- the request never used its slot
        local v = redis.call('HMGET', key, 'limit', 'remaining', 'reset_at', 'blocked_until')
        local limit, remaining = tonumber(v[1]), tonumber(v[2])
        if limit and remaining and (tonumber(v[3]) or 0) > now and (tonumber(v[4]) or 0) <= now then
          redis.call('HSET', key, 'remaining', math.min(remaining + refund, limit))
        end
      end

    elseif kind == 'block' then -- value = {retry_after seconds}
      local blocked = math.max(tonumber(redis.call('HGET', key, 'blocked_until')) or 0, now + math.floor(value[1] * 1000))
      redis.call('HSET', key, 'blocked_until', blocked, 'reset_at', blocked, 'remaining', 0)
      redis.call('HDEL', key, 'probe_id', 'limit', 'window') -- forget the limit, the first caller after the block probes
      for _, field in ipairs(redis.call('HKEYS', key)) do -- void earlier grants
        if string.sub(field, 1, 1) == 'g' then
          redis.call('HDEL', key, field)
        end
      end
      redis.call('PEXPIRE', key, TTL)

    elseif kind == 'bucket' then -- value = {limit, remaining, reset_after seconds}
      local limit, remaining, after = value[1], value[2], math.floor(value[3] * 1000)
      local v = redis.call('HMGET', key, 'limit', 'remaining', 'reset_at', 'window', 'blocked_until')
      local old_limit, old_remaining = tonumber(v[1]), tonumber(v[2])
      local old_reset, old_window, blocked = tonumber(v[3]) or 0, tonumber(v[4]) or 0, tonumber(v[5]) or 0
      if after > 0 and blocked <= now then
        local live = old_limit and old_reset > now -- merge into a running window, else start one
        redis.call('HSET', key,
          'limit', live and math.max(limit, old_limit) or limit,
          'remaining', live and math.min(old_remaining, remaining) or remaining,
          'reset_at', live and math.max(old_reset, now + after) or (now + after),
          'window', math.max(old_window, after))
        redis.call('HDEL', key, 'probe_id', 'one_shot')
        redis.call('PEXPIRE', key, TTL)
      end
    end
  end

  local function grant(key, queue) -- gives freed slots to the front of the queue (charged now), returns their tickets
    local v = redis.call('HMGET', key, 'limit', 'remaining', 'reset_at', 'blocked_until', 'probe_id', 'one_shot')
    local limit, remaining = tonumber(v[1]), tonumber(v[2]) or 0
    local reset_at, blocked_until = tonumber(v[3]) or 0, tonumber(v[4]) or 0
    local tickets = {}
    local one_shot = v[6] == '1' -- nothing to count, everyone waiting may go
    if not one_shot and (not limit or v[5] or blocked_until > now or reset_at <= now) then
      return tickets -- limit unknown, probe running, blocked or window ended (those waiters wake on their own timer)
    end
    local expires = one_shot and now + GRANT_TTL or reset_at -- an unclaimed grant is forgotten with its window
    while one_shot or remaining > 0 do
      local head = redis.call('ZRANGE', queue, 0, 0)[1]
      if not head then
        break
      end
      redis.call('ZREM', queue, head)
      if redis.call('HEXISTS', key, 'w' .. head) == 1 then -- skip the ones that died waiting
        redis.call('HDEL', key, 'w' .. head)
        redis.call('HSETEX', key, 'PXAT', expires, 'FIELDS', 1, 'g' .. head, 1)
        tickets[#tickets + 1] = tonumber(head)
        if not one_shot then
          remaining = remaining - 1
        end
      end
    end
    if not one_shot and #tickets > 0 then
      redis.call('HSET', key, 'remaining', remaining)
    end
    return tickets
  end

  for _, message in ipairs(messages) do
    apply(message[1], message[2], KEYS[message[3]], KEYS[message[4]])
  end

  redis.call('SPUBLISH', ARGV[3], ARGV[2]) -- sharded, same {auth_id} tag as the keys so it stays in the shard

  local granted, done = {}, {}
  for _, message in ipairs(messages) do
    local kind = message[1]
    if (kind == 'bucket' or kind == 'release' or kind == 'one_shot') and not done[message[3]] then
      done[message[3]] = true
      local tickets = grant(KEYS[message[3]], KEYS[message[4]])
      if #tickets > 0 then
        granted[#granted + 1] = {'grant', ARGV[6], message[5], tickets}
      end
    end
  end
  if #granted > 0 then
    redis.call('SPUBLISH', ARGV[3], cjson.encode({v = tonumber(ARGV[5]), o = ARGV[4], m = granted}))
  end
  return 1
end)
