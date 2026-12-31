-- Run by run.py inside the terminal under test.
vim.opt.runtimepath:prepend('.')
-- Leave one row for the viewer timeline and one for the command line.
vim.o.laststatus = 0
local log = assert(io.open(vim.env.MEDIA_LOG, 'w'))
local function event(name, data)
  log:write(vim.json.encode({ vim.uv.hrtime() / 1e9, name, data }), '\n')
  log:flush()
end
vim.notify = function(msg) event('error', msg) end
local submits = {}
local start, send = vim.fn.jobstart, vim.api.nvim_chan_send
vim.fn.jobstart = function(args, opts)
  local stdout, stderr, exit = opts.on_stdout, opts.on_stderr, opts.on_exit
  local partial = ''
  opts.on_stdout = function(id, lines)
    for i, part in ipairs(lines) do
      if #partial < 512 then partial = partial .. part:sub(1, 512) end
      if i < #lines then
        if partial:sub(1, 1) == '{' then event('control', vim.json.decode(partial)) end
        partial = ''
      end
    end
    stdout(id, lines)
  end
  opts.on_stderr = function(id, lines)
    event('stderr', table.concat(lines))
    stderr(id, lines)
  end
  opts.on_exit = function(id, status)
    event('exit', status)
    exit(id, status)
  end
  local job = start(args, opts)
  event('job', {vim.fn.getpid(), vim.fn.jobpid(job)})
  return job
end
vim.api.nvim_chan_send = function(channel, frame)
  local t = vim.uv.hrtime()
  send(channel, frame)
  if frame == '\027[?1049h' then return end
  submits[#submits + 1] = { t / 1e9, (vim.uv.hrtime() - t) / 1000 }
end

local media = require('media')
media.setup({ renderer = 'cell', helper = vim.env.MEDIA_HELPER, fps = tonumber(vim.env.MEDIA_RATE) })
vim.schedule(function()
  event('editor', { vim.o.columns, vim.o.lines, vim.o.termguicolors })
  media.open(vim.env.MEDIA_FIXTURES .. '/still with spaces.jpg')
  vim.defer_fn(function()
    event('video', true)
    local buf = media.open(vim.env.MEDIA_FIXTURES .. '/bench.mkv')
    vim.api.nvim_create_autocmd('BufWipeout', { buffer = buf, callback = function()
      event('closed', submits)
      vim.defer_fn(function() vim.cmd('qa!') end, 650)
    end })
  end, 950)
end)
