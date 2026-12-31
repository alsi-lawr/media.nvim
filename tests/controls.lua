-- Run in the normal event loop so Neovim dispatches mouse input.
vim.opt.runtimepath:prepend('.')
local api = vim.api
local media = require('media')
local root = assert(vim.env.MEDIA_FIXTURES) .. '/'
local helper = assert(vim.env.MEDIA_HELPER)

local function wait(condition)
  assert(vim.wait(3000, condition, 5), 'viewer did not update')
end

local function press(keys)
  api.nvim_feedkeys(vim.keycode(keys), 'mx', false)
end

local function later(test)
  vim.defer_fn(function()
    local ok, err = xpcall(test, debug.traceback)
    if not ok then print(err) vim.cmd('cquit!') end
  end, 50)
end

local function bar()
  vim.cmd.redraw()
  local pos = api.nvim_win_get_position(0)
  local row = pos[1] + api.nvim_win_get_height(0) + 1
  local cells = {}
  for i = 1, api.nvim_win_get_width(0) do
    cells[i] = vim.fn.screenstring(row, pos[2] + i)
  end
  return table.concat(cells)
end

local function mouse(button, action, fraction)
  local pos = api.nvim_win_get_position(0)
  api.nvim_input_mouse(button, action, '', 0, pos[1] + api.nvim_win_get_height(0),
    pos[2] + math.floor(api.nvim_win_get_width(0) * fraction))
end

local function remap()
  media.setup({ helper = helper, keys = {
    close = 'x', pause = 'p', loop = 'r', seek_back = false, seek_forward = { 'f', 'F' },
    zoom_in = '+', zoom_out = '-', scrub = 'right',
  } })
  assert(media.open(root .. 'sync.mkv'))
  wait(function() return vim.b.media_loop == false end)
  for _, key in ipairs({ 'h', 'l', '<Left>', '<Right>', 'q', 'j', 'k', 'L', '<Space>', '<LeftMouse>' }) do
    assert(vim.fn.maparg(key, 'n', false, true).buffer ~= 1, key)
  end
  for _, key in ipairs({ 'p', 'r', 'f', 'F', '+', '-', 'x', '<RightMouse>', '<RightDrag>', '<RightRelease>' }) do
    assert(vim.fn.maparg(key, 'n', false, true).buffer == 1, key)
  end
  press('pr++++')
  wait(function() return vim.b.media_zoom == 2 and vim.b.media_loop end)
  mouse('right', 'press', 0.5)
  mouse('right', 'release', 0.5)
  later(function()
    wait(function() return bar():find('0:05') end)
    press('x')
    assert(#api.nvim_list_wins() == 1)
    print('viewer controls passed')
    vim.cmd('qa!')
  end)
end

local function dragged()
  wait(function() return bar():find('0:08') end)
  press('L')
  wait(function() return vim.b.media_loop and bar():find('LOOP') end)
  press('q')
  assert(#api.nvim_list_wins() == 1)
  remap()
end

local function clicked()
  wait(function() return bar():find('0:05') end)
  mouse('left', 'drag', 0.8)
  mouse('left', 'release', 0.8)
  later(dragged)
end

local function test()
  media.setup({ helper = helper, renderer = 'cell' })
  assert(media.open(root .. 'sync.mkv'))
  wait(function() return vim.b.media_loop == false and bar():find('0:10') end)
  press('<Space>jjjj')
  wait(function() return vim.b.media_zoom == 2 end)
  press('kkkk')
  wait(function() return vim.b.media_zoom == 1 end)
  mouse('left', 'press', 0.5)
  later(clicked)
end

later(test)
vim.defer_fn(function() vim.cmd('cquit!') end, 15000)
