-- Run in the normal event loop so Neovim dispatches mouse input.
vim.opt.runtimepath:prepend('.')
local api = vim.api
local media = require('media')
local root = assert(vim.env.MEDIA_FIXTURES) .. '/'
local helper = assert(vim.env.MEDIA_HELPER)
local host = api.nvim_get_current_win()
local explorer

local function check_layout(scale)
  local split = vim.fn.getwininfo(host)[1]
  local width = math.floor(split.width * scale)
  local height = math.floor((split.height - 1) * scale)
  local row = split.winrow - 1 + split.winbar + math.floor((split.height - 1 - height) / 2)
  local col = split.wincol - 1 + math.floor((split.width - width) / 2)
  assert(api.nvim_win_get_width(0) == width and api.nvim_win_get_height(0) == height)
  assert(vim.deep_equal(api.nvim_win_get_position(0), { row, col }))
  assert(col > api.nvim_win_get_width(explorer))
end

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
    zoom_in = '+', zoom_out = '-', scrub = 'right', click = 'middle',
  } })
  assert(media.open(root .. 'sync.mkv'))
  wait(function() return vim.b.media_loop == false end)
  for _, key in ipairs({ 'h', 'l', '<Left>', '<Right>', 'q', 'j', 'k', 'L', '<Space>', '<LeftMouse>' }) do
    assert(vim.fn.maparg(key, 'n', false, true).buffer ~= 1, key)
  end
  for _, key in ipairs({ 'p', 'r', 'f', 'F', '+', '-', 'x', '<MiddleMouse>', '<RightMouse>', '<RightDrag>', '<RightRelease>' }) do
    assert(vim.fn.maparg(key, 'n', false, true).buffer == 1, key)
  end
  press('pr----')
  wait(function() return vim.b.media_zoom == 0.6 and vim.b.media_loop end)
  press('++++')
  assert(vim.b.media_zoom == 1)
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
  assert(vim.b.media_paused)
  press('L')
  wait(function() return vim.b.media_loop and bar():find('LOOP') end)
  press('q')
  assert(api.nvim_get_current_win() == host and #api.nvim_list_wins() == 2)
  api.nvim_win_close(explorer, true)
  remap()
end

local function clicked()
  wait(function() return bar():find('0:05') end)
  mouse('left', 'drag', 0.8)
  mouse('left', 'release', 0.8)
  later(dragged)
end

local function click_video()
  local pos = api.nvim_win_get_position(0)
  for _, action in ipairs({ 'press', 'release' }) do
    api.nvim_input_mouse('left', action, '', 0, pos[1] + 2, pos[2] + 2)
  end
end

local function resumed()
  wait(function() return vim.b.media_paused == false end)
  press('<Space>')
  wait(function() return vim.b.media_paused end)
  mouse('left', 'press', 0.5)
  later(clicked)
end

local function paused()
  wait(function() return vim.b.media_paused end)
  press('kkkkk')
  assert(vim.b.media_zoom == 0.5)
  check_layout(0.5)
  vim.o.columns, vim.o.lines = 160, 52
  api.nvim_exec_autocmds('VimResized', {})
  check_layout(0.5)
  wait(function() return bar():find('0:10') end)
  press(('k'):rep(10))
  assert(vim.b.media_zoom == 0.2)
  check_layout(0.2)
  press(('j'):rep(10))
  assert(vim.b.media_zoom == 1)
  check_layout(1)
  local rows, cols = api.nvim_win_get_height(0), api.nvim_win_get_width(0)
  wait(function() return api.nvim_buf_get_lines(0, rows - 1, rows, false)[1] == ('▀'):rep(cols) end)
  assert(vim.b.media_paused)
  click_video()
  later(resumed)
end

local function test()
  vim.cmd('topleft 20vnew')
  explorer = api.nvim_get_current_win()
  vim.wo.winfixwidth = true
  api.nvim_set_current_win(host)
  vim.wo.winbar = 'File'
  media.setup({ helper = helper, renderer = 'cell' })
  assert(media.open(root .. 'sync.mkv'))
  wait(function() return vim.b.media_loop == false and bar():find('0:10') end)
  check_layout(1)
  api.nvim_win_set_width(explorer, 26)
  later(function()
    check_layout(1)
    assert(bar():find('0:10'))
    click_video()
    later(paused)
  end)
end

later(test)
vim.defer_fn(function() vim.cmd('cquit!') end, 15000)
