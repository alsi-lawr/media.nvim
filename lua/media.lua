local api = vim.api
local M = {}
local active
local root = vim.fn.fnamemodify(debug.getinfo(1, 'S').source:sub(2), ':p:h:h')
local defaults = { helper = root .. '/target/release/media-nvim', workers = 1, fps = 30, cells = 1920, hwdec = false }
local maxima = { workers = 4, fps = 30, cells = 4096 }
local config = defaults

function M.setup(options)
  assert(type(options) == 'table', 'media.setup expects a table')
  local next_config = vim.deepcopy(defaults)
  for name, value in pairs(options) do
    if name == 'hwdec' then
      assert(type(value) == 'boolean', 'media.hwdec must be a boolean')
      next_config.hwdec = value
    elseif name == 'helper' then
      assert(type(value) == 'string' and value ~= '', 'media.helper must be a path')
      next_config.helper = value
    else
      assert(maxima[name], 'unknown media option ' .. tostring(name))
      assert(type(value) == 'number' and value > 0 and value % 1 == 0,
        'media.' .. name .. ' must be a positive integer')
      next_config[name] = math.min(value, maxima[name])
    end
  end
  config = next_config
end

local function report(message)
  vim.notify('media.nvim: ' .. message, vim.log.levels.ERROR)
end

local function owns_window(s)
  return s.win and api.nvim_win_is_valid(s.win) and api.nvim_win_get_buf(s.win) == s.buf
end

local function cancel(timer)
  if timer and not timer:is_closing() then
    timer:stop()
    timer:close()
  end
end

local function close(s, reason, exiting)
  if active ~= s then return end
  active = nil
  cancel(s.startup)
  api.nvim_del_augroup_by_id(s.group)
  if s.job and s.job > 0 and not s.exited then
    pcall(vim.fn.chansend, s.job, '{"v":1,"op":"stop"}\n')
    local function stop()
      if not s.exited then pcall(vim.fn.jobstop, s.job) end
    end
    if exiting then stop() else s.shutdown = vim.defer_fn(stop, 350) end
  end
  if not exiting then
    if owns_window(s) then pcall(api.nvim_win_close, s.win, true) end
    if api.nvim_buf_is_valid(s.buf) then pcall(api.nvim_buf_delete, s.buf, { force = true }) end
  end
  if reason then report(reason) end
end

function M.close()
  if active then close(active) end
end

local function send(s, control)
  if active ~= s then return end
  control.v = 1
  local line = vim.json.encode(control) .. '\n'
  local ok, n = pcall(vim.fn.chansend, s.job, line)
  if not ok or n ~= #line then close(s, 'failed to send ' .. control.op) end
end

local function geometry(cells)
  local w, h = vim.o.columns, math.max(1, vim.o.lines - vim.o.cmdheight - 1)
  local scale = math.min(1, math.sqrt(cells / (w * h)))
  local width = math.min(cells, math.max(1, math.floor(w * scale)))
  local height = math.min(2048, math.floor(cells / width), math.max(1, math.floor(h * scale)))
  return {
    relative = 'editor', style = 'minimal', width = width, height = height,
    col = math.floor((w - width) / 2), row = math.floor((h - height) / 2),
  }
end

local function resize(s)
  if active ~= s or not owns_window(s) then return end
  local box = geometry(s.config.cells)
  api.nvim_win_set_config(s.win, box)
  if not s.ready or (s.cols == box.width and s.rows == box.height) then return end
  s.cols, s.rows = box.width, box.height
  s.generation = s.generation + 1
  send(s, { op = 'resize', generation = s.generation, cols = s.cols, rows = s.rows })
end

local function frame(s, line)
  local generation, seq, drawing = line:match('^F (%d+) (%d+)\t([^\n\r\t]+)$')
  generation, seq = tonumber(generation), tonumber(seq)
  if not s.ready or not drawing or generation < 1 or generation > s.generation or seq < 1 then
    return close(s, 'invalid frame')
  end
  if seq <= s.last then return end
  if s.pending then return close(s, 'helper exceeded frame credit') end
  s.last, s.pending = seq, true
  vim.schedule(function()
    if active ~= s then return end
    if not owns_window(s) then return close(s) end
    if generation == s.generation then
      local ok, err = pcall(api.nvim_chan_send, s.term, drawing)
      if not ok then return close(s, tostring(err)) end
    end
    -- A stale frame retires exactly its own credit without painting.
    s.pending = false
    send(s, { op = 'credit', generation = generation, seq = seq })
  end)
end

local function record(s, line)
  if line:sub(1, 2) == 'F ' then return frame(s, line) end
  local ok, data = pcall(vim.json.decode, line)
  if not ok or type(data) ~= 'table' or data.v ~= 1 then
    return close(s, 'invalid or incompatible helper protocol')
  end
  if (data.event == 'ready' or data.event == 'state') and owns_window(s) then
    if data.event == 'ready' then
      vim.b[s.buf].media_hwdec_requested = data.hwdec_requested or 'unknown'
    end
    if data.hwdec ~= nil or data.event == 'ready' then
      vim.b[s.buf].media_hwdec = type(data.hwdec) == 'string' and data.hwdec or 'unknown'
    end
  end
  if data.event == 'error' then
    close(s, tostring(data.message))
  elseif data.event == 'ready' and not s.ready and data.generation == 1 then
    cancel(s.startup)
    s.ready = true
    resize(s)
  elseif not s.ready or (data.event ~= 'state' and data.event ~= 'end') then
    close(s, 'unexpected helper event')
  end
end

local function consume(s, lines)
  for i, part in ipairs(lines) do
    if active ~= s then return end
    if #s.partial + #part > 196704 then return close(s, 'oversized record') end
    s.partial = s.partial .. part
    if i < #lines then
      local line = s.partial
      s.partial = ''
      record(s, line)
    end
  end
end

local function controls(s)
  local function map(key, action)
    vim.keymap.set('n', key, action, { buffer = s.buf, silent = true, nowait = true })
  end
  map('q', function() close(s) end)
  map('<Space>', function()
    if s.ready then send(s, { op = 'pause' }) end
  end)
  local function seek(seconds)
    if active ~= s or not s.ready then return end
    s.generation = s.generation + 1
    send(s, { op = 'seek', seconds = seconds, generation = s.generation })
  end
  map('<Left>', function() seek(-5) end)
  map('<Right>', function() seek(5) end)
  local function lost()
    vim.schedule(function() close(s) end)
  end
  api.nvim_create_autocmd({ 'BufWinLeave', 'BufWipeout' }, {
    buffer = s.buf, group = s.group, callback = lost,
  })
  api.nvim_create_autocmd('WinClosed', { pattern = tostring(s.win), group = s.group, callback = lost })
  api.nvim_create_autocmd('TabLeave', { group = s.group, callback = lost })
  api.nvim_create_autocmd('VimLeavePre', {
    group = s.group, callback = function() close(s, nil, true) end,
  })
  api.nvim_create_autocmd('VimResized', { group = s.group, callback = function() resize(s) end })
end

local function launch(s, box, path)
  s.win = api.nvim_open_win(s.buf, true, box)
  s.term = api.nvim_open_term(s.buf, {})
  -- The alternate screen prevents resize reflow from creating scrollback.
  api.nvim_chan_send(s.term, '\027[?1049h')
  vim.bo[s.buf].bufhidden = 'wipe'
  controls(s)
  local job = vim.fn.jobstart({ s.config.helper }, {
    on_stdout = function(_, lines) consume(s, lines) end,
    on_stderr = function(_, lines)
      s.diagnostic = (s.diagnostic .. table.concat(lines, '\n')):sub(1, 512)
    end,
    on_exit = function(_, status)
      s.exited = true
      cancel(s.shutdown)
      if active == s then close(s, 'helper exited (' .. status .. ') ' .. s.diagnostic) end
    end,
  })
  if job <= 0 then return close(s, 'could not start helper') end
  s.job = job
  s.startup = vim.defer_fn(function() close(s, 'helper did not become ready') end, 5000)
  send(s, {
    op = 'open', path = path, cols = s.cols, rows = s.rows,
    workers = s.config.workers, fps = s.config.fps, cells = s.config.cells,
    -- Older v1 helpers reject unknown fields. Only send the opt-in.
    hwdec = s.config.hwdec or nil,
  })
  return s.buf
end

function M.open(path)
  if type(path) ~= 'string' or path == '' or path:match('^%a[%w+.-]*://') then
    return report('expected a local path')
  end
  if vim.env.TERM == 'dumb' then return report('unsupported terminal') end
  path = vim.fn.fnamemodify(path, ':p')
  if vim.fn.executable(config.helper) ~= 1 then return report('missing helper ' .. config.helper) end
  M.close()
  local box = geometry(config.cells)
  local s = {
    config = config, cols = box.width, rows = box.height, generation = 1,
    partial = '', last = 0, diagnostic = '',
    buf = api.nvim_create_buf(false, true),
    group = api.nvim_create_augroup('MediaViewer', {}),
  }
  active = s
  local ok, result = pcall(launch, s, box, path)
  if not ok then return close(s, tostring(result)) end
  return result
end

return M
