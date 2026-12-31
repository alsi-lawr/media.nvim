-- Run after installing the release helper and generating the fixtures.
vim.opt.runtimepath:prepend('.')
vim.cmd.runtime('plugin/media.lua')
local api = vim.api
local media = require('media')
local source = api.nvim_get_current_buf()
local messages, jobs = {}, {}
vim.notify = function(message) messages[#messages + 1] = message end
local start = vim.fn.jobstart
vim.fn.jobstart = function(args, opts)
  local on_exit = opts.on_exit
  opts.on_exit = function(id, status)
    jobs[id] = nil
    on_exit(id, status)
  end
  local id = start(args, opts)
  jobs[id] = vim.fn.jobpid(id)
  return id
end
local function wait(predicate)
  assert(vim.wait(2000, predicate, 5), vim.inspect(messages))
end
local function clean()
  wait(function() return next(jobs) == nil end)
  assert(api.nvim_get_current_buf() == source)
  assert(#api.nvim_list_wins() == 1 and #api.nvim_list_bufs() == 1)
  for _, autocmd in ipairs(api.nvim_get_autocmds({})) do
    assert(autocmd.group_name ~= 'MediaViewer')
  end
  for _, channel in ipairs(api.nvim_list_chans()) do
    assert(channel.mode ~= 'terminal')
  end
end
local root = assert(vim.env.MEDIA_FIXTURES)
for i = 1, 20 do
  local buf = media.open(root .. (i % 2 == 0 and '/sync.mkv' or '/still.png'))
  wait(function() return api.nvim_buf_get_lines(buf, 0, 1, false)[1]:find('▀') ~= nil end)
  media.close()
  clean()
end
assert(#messages == 0, vim.inspect(messages))
media.open(root .. '/corrupt.mp4')
clean()
assert(#messages == 1, vim.inspect(messages))
if vim.env.MEDIA_BROKEN_HELPER then
  media.setup({ helper = vim.env.MEDIA_BROKEN_HELPER })
  media.open(root .. '/sync.mkv')
  clean()
  assert(#messages == 2 and messages[2]:find('libmpv'), vim.inspect(messages))
end
print('20 clean cycles', vim.inspect(messages))
