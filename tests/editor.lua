-- nvim -u NONE -i NONE --headless -l tests/editor.lua
vim.opt.runtimepath:prepend('.')
vim.cmd.runtime('plugin/media.lua')
local media = require('media')
local api = vim.api
local errors, submissions = {}, {}
local source = api.nvim_get_current_buf()
local helper = vim.fn.fnamemodify('tests/fake-helper.py', ':p')
local log = assert(vim.env.MEDIA_TEST_LOG)
local old_send = api.nvim_chan_send
api.nvim_chan_send = function(chan, drawing)
  if drawing ~= '\027[?1049h' then table.insert(submissions, drawing) end
  return old_send(chan, drawing)
end
vim.notify = function(msg) table.insert(errors, msg) end

local function wait(predicate)
  assert(vim.wait(2000, predicate, 5), vim.inspect(errors))
end
local function controls()
  local result = {}
  for _, line in ipairs(vim.fn.readfile(log)) do
    table.insert(result, vim.json.decode(line))
  end
  return result
end
local function done(pid)
  wait(function() return not vim.uv.kill(pid, 0) end)
end
local function press(key)
  api.nvim_feedkeys(api.nvim_replace_termcodes(key, true, false, true), 'mx', false)
end
local function open(name)
  local before = #submissions
  local buf = assert(media.open(name))
  wait(function() return #submissions > before end)
  local commands = controls()
  return buf, commands[#commands].pid
end

vim.fn.writefile({}, log)
api.nvim_buf_set_lines(source, 0, -1, false, { 'preserve me' })
local original = vim.fn.maparg('q', 'n')
for _, invalid in ipairs({ { auto = 1 }, { fps = 0 }, { workers = 1.5 }, { cells = -1 }, { bogus = 3 }, { fps = '10' }, { hwdec = 'auto' }, { hwdec = 1 } }) do
  assert(not pcall(media.setup, invalid))
end

for _, invalid in ipairs({
  { loop = true }, { keys = true }, { keys = { zoom = 'z' } }, { keys = { pause = '' } },
  { keys = { seek_back = {} } }, { keys = { close = 'j' } }, { keys = { scrub = 'up' } }, { keys = { click = true } },
  { keys = { pause = '<LeftMouse>' } },
}) do
  assert(not pcall(media.setup, invalid))
end

media.setup({ helper = helper, hwdec = true, workers = 999, fps = 999, cells = 99999 })
local original_win = api.nvim_get_current_win()
vim.o.hidden = false
vim.wo.number = true
local path = './with space % #.jpg'
vim.cmd('Media ' .. vim.fn.fnameescape(path))
local viewer = api.nvim_get_current_buf()
assert(api.nvim_get_current_win() == original_win and #vim.fn.win_findbuf(source) == 0)
assert(vim.bo[source].modified and not vim.wo.number)
vim.o.hidden = true
wait(function() return #controls() >= 2 end)
local first = controls()[1]
assert(first.hwdec == true)
assert(vim.b[viewer].media_hwdec == 'unknown')
assert(first.path == vim.fn.fnamemodify(path, ':p'))
assert(first.workers == 4 and first.fps == 30 and first.cells == 65536)
assert(vim.fn.maparg('q', 'n', false, true).buffer == 1)
press('<Space>')
vim.o.columns = 63
api.nvim_exec_autocmds('VimResized', {})
wait(function() return #controls() >= 6 end)
press('<Right>')
wait(function() return #controls() >= 9 end)
press('<Left>')
wait(function() return #controls() >= 12 end)
local requests = controls()
assert(requests[3].op == 'pause' and requests[4].op == 'resize')
assert(requests[7].op == 'step' and requests[7].direction == 1 and requests[10].direction == -1)
assert(#submissions == 4 and submissions[4]:find('fresh%-4'))
local seq = 1
for _, request in ipairs(requests) do
  if request.op == 'credit' then
    assert(request.seq == seq)
    seq = seq + 1
  end
end
assert(seq == 8)
press('q')
done(first.pid)
assert(not api.nvim_buf_is_valid(viewer))
assert(api.nvim_get_current_buf() == source and vim.fn.maparg('q', 'n') == original)
assert(api.nvim_buf_get_lines(source,0,1,false)[1] == 'preserve me')
assert(api.nvim_get_current_win() == original_win and vim.wo.number and vim.bo[source].modified)
vim.wo.number = false

media.setup({ helper = helper })
local previous, hung = open('hang')
for _, request in ipairs(controls()) do
  if request.pid == hung and request.op == 'open' then assert(request.fps == 30 and request.hwdec == nil) end
end
local current, replacement = open('replacement')
done(hung)
assert(not api.nvim_buf_is_valid(previous) and api.nvim_buf_is_valid(current))
local win = api.nvim_get_current_win()
api.nvim_win_set_buf(win, source)
done(replacement)
assert(api.nvim_win_is_valid(win) and api.nvim_win_get_buf(win) == source)
assert(#api.nvim_list_wins() == 1)

local buf, pid = open('wipe')
api.nvim_buf_delete(buf, {force = true})
done(pid)
vim.cmd('vnew')
local _, closed = open('closed')
api.nvim_win_close(0, true)
done(closed)
local _, tab = open('tab')
vim.cmd('tabnew')
done(tab)
vim.cmd('tabclose')
assert(#errors == 0, vim.inspect(errors))

for _, mode in ipairs({ 'incompatible', 'oversized', 'crash' }) do
  local before = #errors
  local failed = media.open(mode)
  wait(function() return #errors > before end)
  assert(not api.nvim_buf_is_valid(failed))
  assert(#errors == before + 1)
end
media.setup({ helper = '/missing/media-nvim' })
assert(not media.open(path) and errors[#errors]:find('missing helper'))
assert(api.nvim_get_current_buf() == source)
local term = vim.env.TERM
vim.env.TERM = 'dumb'
assert(not media.open(path) and errors[#errors]:find('unsupported terminal'))
vim.env.TERM = term

media.setup({ helper = helper })
local saved_send = vim.fn.chansend
vim.fn.chansend = function() return 1 end
local failed = media.open('partial')
vim.fn.chansend = saved_send
assert(not api.nvim_buf_is_valid(failed) and errors[#errors]:find('failed to send open'))

if vim.env.MEDIA_FIXTURES then
  media.setup({ helper = vim.env.MEDIA_HELPER, hwdec = true, keys = { scrub = false, click = false } })
  local real = open(vim.env.MEDIA_FIXTURES .. '/sync.mkv')
  assert(vim.fn.maparg('<LeftMouse>', 'n', false, true).buffer ~= 1)
  assert(vim.b[real].media_hwdec_requested == 'auto-copy')
  assert(vim.b[real].media_hwdec == 'no')
  press('<Space>')
  vim.wait(150)
  for _, dims in ipairs({ {52,18}, {80,26}, {64,22}, {80,26} }) do
    local count = #submissions
    vim.o.columns, vim.o.lines = dims[1], dims[2]
    api.nvim_exec_autocmds('VimResized', {})
    wait(function() return #submissions > count end)
    wait(function()
      local rows = api.nvim_buf_get_lines(real, 0, -1, false)
      if #rows ~= dims[2] - 2 then return false end
      if table.remove(rows) ~= '' then return false end
      for _, row in ipairs(rows) do
        if row ~= ('▀'):rep(dims[1]) then return false end
      end
      return true
    end)
  end
  press('q')
end
assert(#errors == 6, vim.inspect(errors))
media.setup({helper = helper})
local _, exit_pid = open('exit')
print('editor checks passed, exit pid', exit_pid)
