local Helper = require('media.helper')
local View = require('media.view')
local graphics = require('media.graphics')
local M = {}
local active

local function report(message)
  vim.notify('media.nvim: ' .. message, vim.log.levels.ERROR)
end

local function close(s, reason, exiting)
  if active ~= s then return end
  active = nil
  if s.helper then s.helper:stop(exiting) end
  s.view:close(exiting)
  if reason then report(reason) end
end

function M.window()
  return active and active.view.win
end

function M.close()
  if active then close(active) end
end

local function change(s, request)
  s.generation = s.generation + 1
  request.generation = s.generation
  s.helper:send(request)
end

local function resize(s, renderer)
  if active ~= s or not s.view:owns_window() then return end
  if not vim.api.nvim_win_is_valid(s.view.host) then return close(s) end
  local cols, rows, spec, changed = s.view:resize(renderer)
  if not s.helper or not s.helper.ready or (not changed and s.cols == cols and s.rows == rows) then return end
  s.cols, s.rows = cols, rows
  change(s, { op = 'resize', cols = cols, rows = rows, graphics = spec })
end

function M.renderer(mode)
  local s = active
  if not s then return end
  s.mode = mode
  if not s.graphics then return end
  local request = {}
  s.request = request
  graphics.select(mode, s.view.image, s.view.group, function(kind, limit)
    if s.request ~= request then return end
    s.view.sixel_limit = limit
    resize(s, kind)
  end)
end

local function frame(s, generation, seq, drawing)
  if not s.helper.ready or generation < 1 or generation > s.generation or seq < 1 then
    return close(s, 'invalid frame')
  end
  if seq <= s.last then return end
  if s.pending then return close(s, 'helper exceeded frame credit') end
  s.last, s.pending = seq, true
  vim.schedule(function()
    if active ~= s then return end
    if not s.view:owns_window() then return close(s) end
    if generation == s.generation then
      local ok, err = pcall(s.view.draw, s.view, drawing)
      if not ok then return close(s, tostring(err)) end
    end
    -- A stale frame retires exactly its own credit without painting.
    s.pending = false
    s.helper:send({ op = 'credit', generation = generation, seq = seq })
  end)
end

local function launch(s, path, options)
  s.cols, s.rows = s.view:open(options.keys, {
    close = function() close(s) end,
    exit = function() close(s, nil, true) end,
    resize = function() resize(s) end,
    pause = function()
      if active == s and s.helper and s.helper.ready then s.helper:send({ op = 'pause' }) end
    end,
    step = function(direction)
      if active == s and s.helper and s.helper.ready and not s.still then
        change(s, { op = 'step', direction = direction })
      end
    end,
    zoom = function(direction)
      if active == s and s.view:zoom(direction) then resize(s) end
    end,
    loop = function()
      if active ~= s or not s.can_loop then return end
      s.looping = not s.looping
      s.helper:send({ op = 'loop', enabled = s.looping })
    end,
    seek = function(fraction)
      if active == s then change(s, { op = 'seekto', fraction = fraction }) end
    end,
  })
  s.helper = Helper.start(options.helper, {
    fail = function(message) close(s, message) end,
    frame = function(...) frame(s, ...) end,
    status = function(data)
      if data.event == 'state' and data.generation and data.generation < s.generation then return end
      s.view:status(data)
      if data.event == 'ready' then
        s.still = data.still
        s.graphics = data.graphics
        s.can_loop = data.looping and not s.still
        resize(s)
        M.renderer(s.mode)
      end
    end,
  })
  s.helper:send({
    op = 'open', path = path, cols = s.cols, rows = s.rows,
    workers = options.workers, fps = options.fps, cells = options.cells,
    -- Older v1 helpers reject unknown fields. Only send the opt-in.
    hwdec = options.hwdec or nil,
  })
  return s.view.buf
end

function M.open(path, config)
  if type(path) ~= 'string' or path == '' or path:match('^%a[%w+.-]*://') then
    return report('expected a local path')
  end
  if vim.env.TERM == 'dumb' then return report('unsupported terminal') end
  path = vim.fn.fnamemodify(path, ':p')
  if vim.fn.executable(config.helper) ~= 1 then return report('missing helper ' .. config.helper) end
  M.close()
  local s = { view = View.new(config.cells), generation = 1, last = 0, mode = config.renderer }
  active = s
  local ok, result = pcall(launch, s, path, config)
  if not ok then return close(s, tostring(result)) end
  return result
end

return M
