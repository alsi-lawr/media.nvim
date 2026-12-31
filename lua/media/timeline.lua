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
  if self.volume and width >= #left + #right + 14 then
    right = right .. ('  Vol %3d%%'):format(self.volume)
  end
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
  self.volume = data.volume
  self:draw()
end

function Timeline:resize(box, visible)
  if not api.nvim_win_is_valid(self.win) then return end
  self.visible = visible
  api.nvim_win_set_config(self.win, {
    relative = 'editor', row = box.row + box.height, col = box.col, width = box.width, hide = not visible,
  })
  self:draw()
end

function Timeline:close()
  if api.nvim_win_is_valid(self.win) then api.nvim_win_close(self.win, true) end
end

function Timeline:fraction(mouse, dragging)
  if not self.visible or not self.start or not api.nvim_win_is_valid(self.win) then return end
  local pos = api.nvim_win_get_position(self.win)
  local col = mouse.screencol - pos[2]
  if not dragging and (mouse.screenrow ~= pos[1] + 1 or col < 1 or col > api.nvim_win_get_width(self.win)) then
    return
  end
  return math.min(1, math.max(0, (col - self.start) / self.span))
end

function Timeline.new(duration)
  local self = setmetatable({ duration = duration, position = 0 }, Timeline)
  -- Draw the bar separately so updates leave paused SIXEL frames intact.
  self.buf = api.nvim_create_buf(false, true)
  vim.bo[self.buf].bufhidden = 'wipe'
  self.win = api.nvim_open_win(self.buf, false, {
    relative = 'editor', row = 0, col = 0, width = 1, height = 1, style = 'minimal',
    focusable = false, noautocmd = true, hide = true, border = 'none',
  })
  return self
end

return Timeline
