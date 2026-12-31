local api = vim.api
local graphics = require('media.graphics')
local Timeline = require('media.timeline')
local keys = require('media.keys')
local View = {}
View.__index = View

local function geometry(cells, level)
  local w, h = vim.o.columns, math.max(1, vim.o.lines - vim.o.cmdheight - 1)
  local scale = math.min(1, math.sqrt(cells / (w * h))) * level / 10
  local width = math.min(4096, cells, math.max(1, math.floor(w * scale)))
  local height = math.min(2048, math.floor(cells / width), math.max(1, math.floor(h * scale)))
  return {
    relative = 'editor', style = 'minimal', border = 'none', width = width, height = height,
    col = math.floor((w - width) / 2), row = math.floor((h - height) / 2),
  }
end

function View.new(cells)
  return setmetatable({
    cells = cells,
    level = 10,
    image = vim.uv.hrtime() % 2147483646 + 1,
    renderer = 'cell',
    buf = api.nvim_create_buf(false, true),
    group = api.nvim_create_augroup('MediaViewer', {}),
  }, View)
end

function View:owns_window()
  return self.win and api.nvim_win_is_valid(self.win) and api.nvim_win_get_buf(self.win) == self.buf
end

function View:close(exiting)
  if self.area then graphics.clear(self.area) end
  api.nvim_del_augroup_by_id(self.group)
  if exiting then return end
  if self.timeline then self.timeline:close() end
  if self:owns_window() then pcall(api.nvim_win_close, self.win, true) end
  if api.nvim_buf_is_valid(self.buf) then pcall(api.nvim_buf_delete, self.buf, { force = true }) end
end

function View:zoom(direction)
  local level = math.min(10, math.max(2, self.level + direction))
  if level == self.level then return false end
  self.level = level
  vim.b[self.buf].media_zoom = level / 10
  return true
end

function View:resize(renderer)
  local box = geometry(self.cells, self.level)
  api.nvim_win_set_config(self.win, box)
  if self.timeline then self.timeline:resize(box.width, box.height) end
  self.renderer = renderer or self.renderer
  local area = graphics.area(self.renderer, self.image, box, self.sixel_scale, self.sixel_limit)
  local changed = not vim.deep_equal(self.area, area)
  if changed then
    if self.area then graphics.clear(self.area) end
    if area then api.nvim_chan_send(self.term, '\027[0m\027[2J\027[H') end
    self.area = area
    vim.b[self.buf].media_renderer = self.renderer
  end
  return box.width, box.height, area and area.spec, changed
end

function View:draw(drawing)
  if self.area then return graphics.draw(self.area, drawing) end
  api.nvim_chan_send(self.term, drawing)
end

function View:status(data)
  if not self:owns_window() then return end
  local buffer = vim.b[self.buf]
  if data.event == 'ready' then
    self.sixel_scale = data.sixel_scale
    buffer.media_hwdec_requested = data.hwdec_requested or 'unknown'
    if data.timeline and not data.still and type(data.duration) == 'number' and data.duration > 0 then
      self.timeline = Timeline.new(self.win, data.duration)
    end
    if not data.still then keys.apply_mouse(self, self.mouse, self.actions) end
  elseif data.event == 'state' then
    if self.timeline then self.timeline:update(data) end
    buffer.media_paused = data.paused
    buffer.media_loop = data.looping
  end
  if data.hwdec ~= nil or data.event == 'ready' then
    buffer.media_hwdec = type(data.hwdec) == 'string' and data.hwdec or 'unknown'
  end
end

function View:open(bindings, actions)
  local box = geometry(self.cells, self.level)
  self.win = api.nvim_open_win(self.buf, true, box)
  self.term = api.nvim_open_term(self.buf, {})
  vim.b[self.buf].media_renderer = self.renderer
  -- The alternate screen prevents resize reflow from creating scrollback.
  api.nvim_chan_send(self.term, '\027[?1049h')
  vim.bo[self.buf].bufhidden = 'wipe'

  vim.b[self.buf].media_zoom = self.level / 10
  self.mouse, self.actions = bindings.mouse, actions
  keys.apply(self.buf, bindings, {
    close = actions.close,
    pause = actions.pause,
    zoom_in = function() actions.zoom(1) end,
    zoom_out = function() actions.zoom(-1) end,
    loop = actions.loop,
    seek_back = function() actions.step(-1) end,
    seek_forward = function() actions.step(1) end,
  })

  local function lost()
    vim.schedule(actions.close)
  end
  api.nvim_create_autocmd({ 'BufWinLeave', 'BufWipeout' }, {
    buffer = self.buf, group = self.group, callback = lost,
  })
  api.nvim_create_autocmd('WinClosed', { pattern = tostring(self.win), group = self.group, callback = lost })
  api.nvim_create_autocmd('TabLeave', { group = self.group, callback = lost })
  api.nvim_create_autocmd('VimLeavePre', { group = self.group, callback = actions.exit })
  api.nvim_create_autocmd('VimResized', { group = self.group, callback = actions.resize })
  return box.width, box.height
end

return View
