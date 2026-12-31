-- Use the real helper with a simulated TUI so CI can delay terminal replies.
vim.opt.runtimepath:prepend('.')
vim.cmd.runtime('plugin/media.lua')
local media = require('media')
local api = vim.api
local probes, output, errors = {}, {}, {}
api.nvim_list_uis = function() return { { chan = 1, stdout_tty = true } } end
api.nvim_ui_send = function(data) output[#output + 1] = data end
vim.tty.request = function(query, opts, reply)
  probes[#probes + 1] = { id = assert(query:match('i=(%d+)')), reply = reply, timeout = opts.on_timeout }
end
vim.notify = function(message) errors[#errors + 1] = message end
vim.env.TMUX, vim.env.STY, vim.env.TERM_PROGRAM = nil, nil, nil

local function wait(predicate)
  assert(vim.wait(3000, predicate, 5), vim.inspect(errors))
end

assert(not pcall(media.setup, { renderer = 'unknown' }))
media.setup({ helper = vim.env.MEDIA_HELPER })
local buf = assert(media.open(assert(vim.env.MEDIA_FIXTURES) .. '/still.png'))
local function cells()
  return api.nvim_buf_get_lines(buf, 0, 1, false)[1]:find('▀', 1, true)
end
wait(function() return #probes == 1 and cells() end)
local first = probes[1]
assert(not first.reply('\027_Gi=0;OK'))
first.reply('\027[?62;4;22c')
assert(first.reply('\027_Gi=' .. first.id .. ';OK'))
wait(function() return #output == 1 end)
assert(vim.b[buf].media_renderer == 'kitty')
assert(output[1]:find('\027_Ga=T', 1, true) and #output[1] > 196704)

vim.env.XTERM_VERSION = 'XTerm(414)'
vim.cmd('MediaRenderer auto')
local second = probes[2]
-- XTerm reports a 500x500 graphics limit on this simulated display.
second.reply('\027P1+R6D61784772617068696353697A65=35303078353030')
vim.env.XTERM_VERSION = nil
second.reply('\027[?62;4;22c')
second.timeout()
wait(function() return #output >= 3 end)
assert(output[2]:find('d=I,i=' .. first.id .. ',', 1, true))
assert(output[3]:find('\027P', 1, true) and vim.b[buf].media_renderer == 'sixel')
assert(output[3]:find('q"1;1;500;275#', 1, true))

vim.cmd('MediaRenderer auto')
api.nvim_set_hl(0, 'Normal', { bg = 0x14161b })
vim.cmd('MediaRenderer cell')
local third = probes[3]
third.reply('\027_Gi=' .. third.id .. ';OK')
wait(cells)
assert(vim.b[buf].media_renderer == 'cell' and #output == 4)
assert(output[4]:find('\027[48;2;20;22;27m', 1, true))
media.renderer('kitty')
probes[4].timeout()
assert(vim.b[buf].media_renderer == 'cell')
media.renderer('kitty')
probes[5].reply('\027_Gi=' .. probes[5].id .. ';OK')
wait(function() return #output == 5 end)
media.close()
assert(output[6]:find('d=I,i=' .. first.id .. ',', 1, true))
assert(#errors == 0, vim.inspect(errors))
print('live renderer checks passed')
