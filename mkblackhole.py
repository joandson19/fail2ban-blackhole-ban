"""Optional native action, with a lazy RouterOS session per jail."""
import runpy
from contextlib import contextmanager
from fail2ban.server.action import ActionBase

class Action(ActionBase):
    def __init__(self, jail, name, **kwargs):
        super().__init__(jail, name)
        self.jail_name = jail.name
        self.module = runpy.run_path('/usr/bin/blackhole-ban')
        self.pool = None
        self.routes = None
        self.module['add'].__globals__['router_session'] = self.session

    def close(self):
        pool, self.pool, self.routes = self.pool, None, None
        if pool is not None:
            pool.disconnect()

    @contextmanager
    def session(self):
        try:
            if self.routes is None:
                self.pool = self.module['connect_pool']()
                self.routes = self.pool.get_api().get_resource('/ip/route')
            yield self.routes
        except Exception:
            self.close()
            raise

    def start(self):
        pass

    def stop(self):
        self.close()

    def operate(self, operation, info=None):
        m = self.module
        with m['state']() as db:
            args = (db, self.jail_name) if info is None else (db, m['validate_ip'](str(info['ip'])), self.jail_name)
            try:
                m[operation](*args)
            except Exception:
                self.close()
                m[operation](*args)
        return True

    def ban(self, aInfo):
        return self.operate('add', aInfo)

    def unban(self, aInfo):
        return self.operate('remove', aInfo)

    def flush(self):
        return self.operate('flush')
