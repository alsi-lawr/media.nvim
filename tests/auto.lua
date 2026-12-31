-- This file is the init script so the first argument exercises a real startup read.
vim.opt.runtimepath:prepend('.')
local api = vim.api
local media = require('media')
local root = assert(vim.env.MEDIA_FIXTURES) .. '/'
local helper = assert(vim.env.MEDIA_HELPER)
local enabled = { auto = true, helper = helper }
local errors, jobs, steps = {}, {}, {}
vim.notify = function(message) errors[#errors + 1] = message end

local start, send = vim.fn.jobstart, vim.fn.chansend
vim.fn.jobstart = function(args, opts)
  local exit = opts.on_exit
  opts.on_exit = function(id, code)
    jobs[id] = nil
    exit(id, code)
  end
  local id = start(args, opts)
  jobs[id] = true
  return id
end
vim.fn.chansend = function(channel, line)
  local cmd = vim.json.decode(line)
  if cmd.op == 'step' then steps[#steps + 1] = cmd.direction end
  return send(channel, line)
end

local function wait(condition)
  assert(vim.wait(4000, condition, 5), vim.inspect(errors))
end

local function press(keys)
  api.nvim_feedkeys(api.nvim_replace_termcodes(keys, true, false, true), 'mx', false)
end

local function edit(path)
  vim.cmd('edit ' .. vim.fn.fnameescape(path))
end

local function visible(timeline)
  wait(function()
    return vim.bo.buftype == 'terminal' and vim.tbl_count(jobs) == 1
      and table.concat(api.nvim_buf_get_lines(0, 0, -1, false)):find('▀', 1, true)
  end)
  assert(#api.nvim_list_wins() == (timeline and 3 or 2))
end

local function stopped()
  wait(function() return next(jobs) == nil end)
  assert(#api.nvim_list_wins() == 1)
end

local function bytes(path)
  local file = assert(io.open(path, 'rb'))
  local contents = file:read('*a')
  file:close()
  return contents
end

local function protected(path, original)
  assert(api.nvim_buf_get_name(0) == path)
  assert(vim.bo.buftype == 'nofile' and not vim.bo.modifiable)
  assert(vim.deep_equal(api.nvim_buf_get_lines(0, 0, -1, false), { '' }))
  assert(not pcall(vim.cmd, 'write!'))
  assert(bytes(path) == original)
end

local first, video = root .. 'still.png', root .. 'Mixed case.Mp4'
local still_bytes = bytes(first)
assert(vim.uv.fs_copyfile(root .. 'silent.mp4', video))
local video_bytes = bytes(video)

local function test()
  visible()
  local width = api.nvim_win_get_width(0)
  press('k')
  assert(vim.b.media_zoom == 0.9 and api.nvim_win_get_width(0) < width)
  press('j')
  assert(vim.b.media_zoom == 1 and api.nvim_win_get_width(0) == width)
  press('hl<Left><Right>')
  assert(#steps == 0)
  press('q')
  stopped()
  protected(first, still_bytes)

  vim.cmd('enew')
  local text = api.nvim_get_current_buf()
  api.nvim_buf_set_lines(text, 0, -1, false, { 'unsaved' })
  edit(video)
  visible(true)
  press('<Space>')
  press('h<Left>l<Right>' .. ('l'):rep(12) .. ('h'):rep(12))
  assert(vim.deep_equal(vim.list_slice(steps, 1, 4), { -1, -1, 1, 1 }))
  assert(#steps == 28)
  for i = 5, 28 do assert(steps[i] == (i <= 16 and 1 or -1)) end
  press('q')
  stopped()
  protected(video, video_bytes)
  assert(vim.bo[text].modified and api.nvim_buf_get_lines(text, 0, 1, false)[1] == 'unsaved')
  assert(vim.fn.maparg('h', 'n') == '')

  edit(video)
  visible(true)
  edit(first)
  visible()
  press('q')
  stopped()
  assert(#errors == 0, vim.inspect(errors))

  local new = false
  api.nvim_create_autocmd('BufNewFile', { pattern = '*.png', callback = function() new = true end })
  edit(root .. 'absent.png')
  assert(new and vim.bo.buftype == '' and vim.bo.modifiable)
  local remote = false
  api.nvim_create_autocmd('BufReadCmd', {
    pattern = 'sample://*', callback = function() remote = true end,
  })
  edit('sample://remote/photo.jpg')
  assert(remote and not vim.b.media_source)
  local ordinary = root .. 'sample.ts'
  vim.fn.writefile({ 'hello' }, ordinary)
  edit(video)
  edit(ordinary)
  vim.wait(80)
  assert(vim.api.nvim_get_current_line() == 'hello' and next(jobs) == nil)

  edit(video)
  media.close()
  vim.wait(80)
  assert(next(jobs) == nil)
  protected(video, video_bytes)

  edit(first)
  media.setup({ auto = false })
  vim.wait(80)
  assert(next(jobs) == nil)
  assert(not pcall(vim.cmd, 'write!') and bytes(first) == still_bytes)
  edit(first)
  assert(vim.bo.buftype == '' and not vim.b.media_source and api.nvim_buf_line_count(0) > 1)
  edit(video)
  assert(vim.bo.buftype == '' and not vim.b.media_source)
  vim.cmd('bwipeout!')

  media.setup({ auto = true, helper = '/missing/media-nvim' })
  edit(first)
  wait(function() return #errors == 1 end)
  assert(errors[1]:find('missing helper'))
  protected(first, still_bytes)
  media.setup(enabled)
  local bad = root .. 'corrupt.mp4'
  local original = bytes(bad)
  edit(bad)
  wait(function() return #errors == 2 end)
  stopped()
  protected(bad, original)
  print('automatic playback checks passed')
end

media.setup(enabled)
media.setup(enabled)
api.nvim_create_autocmd('VimEnter', {
  once = true,
  callback = function()
    vim.schedule(function()
      local ok, err = xpcall(test, debug.traceback)
      if not ok then print(err) vim.cmd('cquit!') end
      vim.cmd('qa!')
    end)
  end,
})
