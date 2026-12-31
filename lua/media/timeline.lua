local api = vim.api
local ns = api.nvim_create_namespace('media.timeline')
local Timeline = {}
Timeline.__index = Timeline

local function clock(seconds)
  return ('%d:%02d'):format(math.floor(seconds / 60), math.floor(seconds % 60))
end

function Timeline:draw()
  local width = api.nvim_win_get_width(self.win) - 2
  if width < 2 then
    self.start = nil
    api.nvim_buf_clear_namespace(self.buf, ns, 0, -1)
    return
  end

  local left = clock(self.position) .. ' '
  local right = ' ' .. clock(self.duration) .. (self.looping and '  LOOP' or '')
  if width < #left + #right + 4 then left, right = '', '' end

  -- Leave a column at each end. Mouse coordinates start at 1.
  self.start = 2 + #left
  self.span = width - #left - #right - 1
  local played = math.floor(self.position / self.duration * self.span + 0.5)
  api.nvim_buf_set_extmark(self.buf, ns, 0, 0, {
    id = 1, virt_text_win_col = 1,
    virt_text = {
      { left, 'FloatFooter' },
      { ('━'):rep(played) .. '●', 'Title' },
      { ('─'):rep(self.span - played), 'Comment' },
      { right, 'FloatFooter' },
    },
  })
end

function Timeline:update(data)
  if not api.nvim_win_is_valid(self.win) then return end
  if data.ended then
    self.position = self.duration
  elseif type(data.position) == 'number' then
    self.position = math.min(self.duration, math.max(0, data.position))
  end
  self.looping = data.looping
  self:draw()
end

function Timeline:resize(width, height)
  if not api.nvim_win_is_valid(self.win) then return end
  api.nvim_win_set_config(self.win, { relative = 'win', win = self.parent, row = height, col = 0, width = width })
  self:draw()
end

function Timeline:close()
  if api.nvim_win_is_valid(self.win) then api.nvim_win_close(self.win, true) end
end

function Timeline:map(buf, mouse_keys, seek)
  local dragging, last
  for event, key in pairs(mouse_keys) do
    vim.keymap.set('n', key, function()
      if not self.start or not api.nvim_win_is_valid(self.win) then return key end
      local mouse = vim.fn.getmousepos()
      local pos = api.nvim_win_get_position(self.win)
      local col = mouse.screencol - pos[2]
      if event == 'Mouse' then
        dragging = mouse.screenrow == pos[1] + 1 and col >= 1 and col <= api.nvim_win_get_width(self.win)
        last = nil
      end
      if not dragging then return key end
      local fraction = math.min(1, math.max(0, (col - self.start) / self.span))
      if fraction ~= last then seek(fraction) end
      last = fraction
      if event == 'Release' then dragging = false end
      return ''
    end, { buffer = buf, expr = true, silent = true, nowait = true })
  end
end

function Timeline.new(parent, buf, duration, seek, mouse_keys)
  local self = setmetatable({ parent = parent, duration = duration, position = 0 }, Timeline)
  -- Updating the video float's border clears native SIXEL frames.
  self.buf = api.nvim_create_buf(false, true)
  vim.bo[self.buf].bufhidden = 'wipe'
  self.win = api.nvim_open_win(self.buf, false, {
    relative = 'win', win = parent, row = api.nvim_win_get_height(parent), col = 0,
    width = api.nvim_win_get_width(parent), height = 1, style = 'minimal',
    focusable = false, noautocmd = true, border = 'none',
  })
  self:map(buf, mouse_keys, seek)
  return self
end

return Timeline
