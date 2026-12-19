"""
task.py - for background task loops.

Defining:
  @discord.task(seconds = 5)
  async def anything():
    ...
  app.add_tasks(anything)

  or @app.task

Controlling:
  anything.start() - starts the loop (use if autostart is false)
  anything.stop()  - stops the loop, can be await-ed to wait for it

Params:
  seconds = seconds to wait before repeating a task after it ends
  autostart = whether to start on app add/cog load, otherwise you start it with .start()
  eager_start = to run immediately, or on next event loop

Task loops will continue errors (waits again).
"""

import logging
from ..abc import Handler, RegistrarMixin

lazy import asyncio
lazy from typing import Any, cast

log = logging.getLogger(__name__)

class Task(Handler):
  def __init__(self, callback = None, name = None, *, seconds, autostart = True, eager_start = True):
    super().__init__(callback, name)
    self.seconds = seconds
    self.autostart = autostart
    self.eager_start = eager_start
    self.app: Any = cast(Any, None) # set by add_tasks
    self.runner = None

  def start(self):
    if not self.app or not self.app.started_at:
      raise ValueError(f'task {self.name!r} cannot start until it is added to an app that has started')
    if self.runner:
      raise ValueError(f'task {self.name!r} is already running')

    async def loop_forever():
      while True:
        try:
          await self.callback()
        except Exception:
          log.exception(f'task {self.name!r} errored')
        await asyncio.sleep(self.seconds)

    method = self.app.spawn if self.eager_start else self.app.defer
    self.runner = method(loop_forever())

  def stop(self): # do 'stop()' to cancel, 'await stop()' to wait too
    if not self.app:
      raise ValueError(f'task {self.name!r} is not added to an app') # required because future is made

    runner, self.runner = self.runner, None
    future = self.app.loop.create_future()

    def callback(task):
      if future.done(): # superset of cancelled(), if future was cancelled from outside
        return
      if not task.cancelled() and (error := task.exception()):
        future.set_exception(error)
      else:
        future.set_result(None)

    if runner:
      runner.add_done_callback(callback)
      runner.cancel()
    else:
      future.set_result(None)
    return future

class TaskMixin(RegistrarMixin):
  def __init__(self, **kwargs):
    super().__init__(**kwargs)
    self.registrars[Task] = (self.add_tasks, self.remove_tasks)
    self.task_handlers = {} # {Task: None}, ordered
    self.tasks_started = False # is true when enter lifespan, so new tasks start now

  def task(self, callback = None, *, name = None, seconds, autostart = True, eager_start = True):
    def wrap(callback):
      handler = Task(callback, name, seconds = seconds, autostart = autostart, eager_start = eager_start)
      self.add_tasks(handler)
      return handler
    return wrap(callback) if callback else wrap

  def add_tasks(self, *tasks):
    for handler in tasks:
      if not isinstance(handler, Task):
        raise ValueError(f'not a task: {handler!r}')
      if handler in self.task_handlers:
        raise ValueError(f'task already added: {handler.name}')
    for handler in tasks:
      self.task_handlers[handler] = None
      handler.app = self
      if self.tasks_started and handler.autostart:
        handler.start()

  def remove_tasks(self, *tasks):
    for handler in tasks:
      if not isinstance(handler, Task):
        raise ValueError(f'not a task: {handler!r}')
    for handler in tasks:
      if handler in self.task_handlers: # may not be added yet e.g. cog failed to load
        handler.stop()
        handler.app = None
        del self.task_handlers[handler]

  async def task_lifespan(self):
    self.tasks_started = True
    for handler in list(self.task_handlers):
      if handler.autostart and not handler.runner:
        handler.start()
    yield
    self.tasks_started = False
    runners = [handler.runner for handler in self.task_handlers if handler.runner]
    for handler in self.task_handlers:
      handler.stop()
    if runners: # wait for cancels to finish
      await asyncio.gather(*runners, return_exceptions = True)

def task(callback = None, *, name = None, seconds, autostart = True, eager_start = True):
  def wrap(callback):
    return Task(callback, name, seconds = seconds, autostart = autostart, eager_start = eager_start)
  return wrap(callback) if callback else wrap
