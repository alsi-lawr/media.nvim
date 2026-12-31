vim.api.nvim_create_user_command('Media', function(args)
  require('media').open(args.args)
end, { nargs = 1, complete = 'file', desc = 'View a local image or video' })
