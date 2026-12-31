-- Exercise either the real plugin or the same virtual terminal with saved drawings.
local api = vim.api
local log = assert(io.open(vim.env.MEDIA_RUN .. '/events', 'a'))
local function note(kind, value)
  log:write(vim.json.encode({vim.uv.hrtime()/1e9, kind, value}), '\n')
  log:flush()
end
vim.notify = function(message) note('error', message) end
vim.opt.runtimepath:prepend('.')
-- Leave one row for the viewer timeline and one for the command line.
vim.o.laststatus = 0
vim.o.termguicolors = true
local send = api.nvim_chan_send
api.nvim_chan_send = function(chan, frame)
  send(chan, frame)
  if #frame > 100 then
    note('sent', frame:match('\027%[2;1H(.-)\027%[3;1H'))
  end
end

local function replay()
  local buf = api.nvim_create_buf(false, true)
  api.nvim_open_win(buf, true, {relative='editor', style='minimal', width=120, height=34, col=0, row=0})
  local chan = api.nvim_open_term(buf, {})
  send(chan, '\027[?1049h')
  local start = vim.uv.hrtime()
  note('start', vim.fn.getpid())
  if vim.env.MEDIA_MODE == 'palette' then
    send(chan, '\027[5;1H\027[38;2;85;170;255;48;2;255;0;85m' .. ('▀'):rep(120))
    return vim.defer_fn(function() vim.cmd('qa!') end, 1100)
  end
  local frames = vim.fn.readfile(vim.env.MEDIA_REPLAY)
  local function paint(i)
    if i > math.min(165, #frames) then return vim.cmd('qa!') end
    api.nvim_chan_send(chan, frames[i])
    local wait = i*1000/30 - (vim.uv.hrtime()-start)/1e6
    vim.defer_fn(function() paint(i+1) end, math.max(0, math.ceil(wait)))
  end
  paint(1)
end

local function live()
  local media = require('media')
  media.setup({renderer='cell', helper=vim.env.MEDIA_HELPER, cells=4096, hwdec=vim.env.MEDIA_MODE=='hardware'})
  local spawn = vim.fn.jobstart
  vim.fn.jobstart = function(args, opts)
    local stdout, stderr = opts.on_stdout, opts.on_stderr
    local partial = ''
    opts.on_stdout = function(id, lines)
      for i, part in ipairs(lines) do
        if #partial < 512 then partial = partial .. part:sub(1, 512) end
        if i < #lines then
          if partial:sub(1,1)=='{' then note('control', vim.json.decode(partial)) end
          partial = ''
        end
      end
      stdout(id, lines)
    end
    opts.on_stderr = function(id, lines)
      note('stats', table.concat(lines))
      stderr(id, lines)
    end
    local id = spawn(args, opts)
    note('start', vim.fn.jobpid(id))
    return id
  end
  note('open', vim.fn.getpid())
  media.open(vim.env.MEDIA_CLIP)
  vim.defer_fn(function()
    media.close()
    vim.defer_fn(function() vim.cmd('qa!') end, 450)
  end, tonumber(vim.env.MEDIA_PLAY_MS))
end

vim.schedule(function()
  note('editor', {vim.o.columns, vim.o.lines})
  if vim.env.MEDIA_MODE == 'replay' or vim.env.MEDIA_MODE == 'palette' then replay() else live() end
end)
