local Helper = {}
Helper.__index = Helper

local function cancel(timer)
  if timer and not timer:is_closing() then
    timer:stop()
    timer:close()
  end
end

function Helper:send(control)
  if self.stopped then return end
  control.v = 1
  local line = vim.json.encode(control) .. '\n'
  local ok, n = pcall(vim.fn.chansend, self.job, line)
  if not ok or n ~= #line then self.fail('failed to send ' .. control.op) end
end

function Helper:stop(exiting)
  self.stopped = true
  cancel(self.startup)
  if self.exited then return end
  pcall(vim.fn.chansend, self.job, '{"v":1,"op":"stop"}\n')
  local function stop()
    if not self.exited then pcall(vim.fn.jobstop, self.job) end
  end
  if exiting then stop() else self.shutdown = vim.defer_fn(stop, 350) end
end

local function record(helper, handlers, line)
  if line:sub(1, 2) == 'F ' then
    local generation, seq, drawing = line:match('^F (%d+) (%d+)\t([^\n\r\t]+)$')
    if not drawing then return helper.fail('invalid frame') end
    return handlers.frame(tonumber(generation), tonumber(seq), drawing)
  end

  local ok, data = pcall(vim.json.decode, line)
  if not ok or type(data) ~= 'table' or data.v ~= 1 then
    return helper.fail('invalid or incompatible helper protocol')
  end
  if data.event == 'error' then
    helper.fail(tostring(data.message))
  elseif data.event == 'ready' and not helper.ready and data.generation == 1 then
    cancel(helper.startup)
    helper.ready = true
    if data.graphics then helper.limit = 8 * 1024 * 1024 end
    handlers.status(data)
  elseif helper.ready and data.event == 'state' then
    handlers.status(data)
  elseif not helper.ready or data.event ~= 'end' then
    helper.fail('unexpected helper event')
  end
end

function Helper.start(path, handlers)
  local helper = setmetatable({ fail = handlers.fail, limit = 196704 }, Helper)
  local parts, bytes, diagnostic = {}, 0, ''
  helper.job = vim.fn.jobstart({ path }, {
    on_stdout = function(_, lines)
      for i, part in ipairs(lines) do
        if helper.stopped then return end
        bytes = bytes + #part
        if bytes > helper.limit then return helper.fail('oversized record') end
        parts[#parts + 1] = part
        if i < #lines then
          record(helper, handlers, table.concat(parts))
          parts, bytes = {}, 0
        end
      end
    end,
    on_stderr = function(_, lines)
      diagnostic = (diagnostic .. table.concat(lines, '\n')):sub(1, 512)
    end,
    on_exit = function(_, status)
      helper.exited = true
      cancel(helper.shutdown)
      if not helper.stopped then helper.fail('helper exited (' .. status .. ') ' .. diagnostic) end
    end,
  })
  if helper.job <= 0 then error('could not start helper', 0) end
  helper.startup = vim.defer_fn(function() helper.fail('helper did not become ready') end, 5000)
  return helper
end

return Helper
