vim.api.nvim_create_user_command('Media', function(args)
  require('media').open(args.args)
end, { nargs = 1, complete = 'file', desc = 'View a local image or video' })

vim.api.nvim_create_user_command('MediaRenderer', function(args)
  require('media').renderer(args.args)
end, {
  nargs = 1,
  complete = function() return { 'auto', 'kitty', 'sixel', 'cell' } end,
  desc = 'Switch the media renderer',
})
