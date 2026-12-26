#!/bin/sh
# 离线检查。只用临时模板和合成值，不读用户配置、不连接数据库或启动服务。
set -eu
cd "$(dirname "$0")"
sh -n ../lullomi.sh
exec python3 -B - <<'PY'
import json
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, call, patch

import native


class ConfigTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        native.CONFIG = Path(tmp.name) / 'config.conf'
        native.STATE = Path(tmp.name)
        native.CURRENT = native.STATE / 'current'
        self.template = Path('config.conf.example').read_text(encoding='utf-8')

    def parse(self, url, username='test_user', port=8000):
        value = self.template.replace('\nurl =', '\nurl = ' + url)
        value = value.replace('\nusername =', '\nusername = ' + username)
        value = value.replace('\npassword =', '\npassword = test#%=value$', 1)
        native.CONFIG.write_text(value.replace('port = 8000', f'port = {port}'))
        return native.config()

    def test_template(self):
        with self.assertRaisesRegex(RuntimeError, 'database.url'):
            native.config()
        self.assertEqual(native.CONFIG.read_text(), self.template)
        if os.name == 'posix':
            self.assertEqual(native.CONFIG.stat().st_mode & 0o077, 0)

    def test_auth_limits(self):
        self.template = self.template.replace('real_ip_proxies =', 'real_ip_proxies = 192.0.2.1')
        cfg = self.parse('postgresql://db.example.com/test')
        self.assertEqual(cfg['LULLOMI_REAL_IP_PROXIES'], '192.0.2.1')
        self.assertEqual(cfg['LULLOMI_REGISTER_LIMIT'], '5')
        self.assertEqual(cfg['LULLOMI_LOGIN_LIMIT'], '10')
        self.template = '\n'.join(line for line in self.template.splitlines()
                                  if not line.startswith(('register_limit', 'login_limit', 'real_ip_proxies')))
        cfg = self.parse('postgresql://db.example.com/test')
        self.assertFalse(cfg['LULLOMI_REAL_IP_PROXIES'] or cfg['LULLOMI_REGISTER_LIMIT'] or cfg['LULLOMI_LOGIN_LIMIT'])

    def test_url(self):
        cfg = self.parse('postgresql://db.example.com:15432/book%20db?sslmode=require', port=9000)
        self.assertEqual(cfg['LULLOMI_HTTP_PORT'], '9000')
        with patch.dict(os.environ, PGHOST='ignored', EMAIL_HOST='ignored', PATH=''):
            env = native.pg_environment(cfg)
        self.assertEqual(env['PGHOST'], 'db.example.com')
        self.assertEqual(env['PGPORT'], '15432')
        self.assertEqual(env['PGDATABASE'], 'book db')
        self.assertEqual(env['PGSSLMODE'], 'require')
        self.assertEqual(env['PGUSER'], 'test_user')
        self.assertEqual(env['PGPASSWORD'], 'test#%=value$')
        self.assertNotIn('EMAIL_HOST', env)

    def test_default_port(self):
        cfg = self.parse('postgresql://[::1]/books')
        self.assertEqual(cfg['LULLOMI_HTTP_PORT'], '8000')
        pg = native.pg_environment(cfg)
        self.assertEqual((pg['PGHOST'], pg['PGPORT'], pg['PGSSLMODE']), ('::1', '5432', 'prefer'))

    def test_invalid_settings(self):
        for url in ['mysql://db/book', 'postgresql://db', 'postgresql:///book',
                    'postgresql://db:0/book', 'postgresql://db:65536/book',
                    'postgresql://db:bad/book', 'postgresql://db/no/db',
                    'postgresql://db/book?sslmode=invalid', 'postgresql://db/book?host=other',
                    'postgresql://user:private@db/book', 'postgresql://db/book#private']:
            with self.subTest(url=url), self.assertRaisesRegex(RuntimeError, 'database.url') as err:
                self.parse(url)
            self.assertNotIn('private', str(err.exception))
        with self.assertRaisesRegex(RuntimeError, 'database.username'):
            self.parse('postgresql://db/book', '')
        with self.assertRaisesRegex(RuntimeError, 'database'):
            self.parse('postgresql://db/book\nmode = local')
        with self.assertRaisesRegex(RuntimeError, 'web.port'):
            self.parse('postgresql://db/book', port=65536)

    def test_saved_keys(self):
        cfg = self.parse('postgresql://db/book')
        initial = native.app_environment(cfg)
        for key in ('LULLOMI_SECRET', 'LULLOMI_MODEL_KEY'):
            with self.subTest(key=key), self.assertRaisesRegex(RuntimeError, '原密钥'):
                native.app_environment({**cfg, key: 'x' * 43 + '='})
        restored = native.app_environment(cfg)
        for key in ('LULLOMI_SECRET', 'LULLOMI_MODEL_KEY'):
            self.assertEqual(restored[key], initial[key])
        next(native.STATE.glob('external-*/keys.json')).unlink()
        with self.assertRaisesRegex(RuntimeError, '原密钥'):
            native.app_environment(cfg)

    def test_no_client_tools_or_database_commands(self):
        cfg = self.parse('postgresql://db/book')
        with patch.dict(os.environ, PATH=''), patch.object(native.sp, 'run') as run:
            env = native.app_environment(cfg)
        run.assert_not_called()
        self.assertEqual(env['PGDATABASE'], 'book')
        self.assertEqual(env['PGUSER'], 'test_user')
        self.assertEqual(env['PGPASSWORD'], 'test#%=value$')
        self.assertNotIn('LULLOMI_BACKUPS', env)

    def test_existing_site_requires_local_keys(self):
        cfg = self.parse('postgresql://db/book')
        native.CURRENT.write_text('site-a')
        with self.assertRaisesRegex(RuntimeError, '原密钥'):
            native.app_environment(cfg)
        self.assertFalse(list(native.STATE.rglob('keys.json')))

    def test_worker_storage_config_does_not_run_backups(self):
        cfg = self.parse('postgresql://db/book')
        cfg['LULLOMI_BACKUPS'] = str(native.STATE / 'backups')
        with patch.object(native.sp, 'run') as run:
            env = native.app_environment(cfg)
        run.assert_not_called()
        self.assertEqual(env['LULLOMI_BACKUPS'], str(Path(cfg['LULLOMI_BACKUPS']).resolve()))
        cfg['LULLOMI_FILES'] = cfg['LULLOMI_BACKUPS']
        with self.assertRaisesRegex(RuntimeError, '相互独立'):
            native.app_environment(cfg)

    def test_keep_existing_worker_backup_path_without_running_tools(self):
        cfg = self.parse('postgresql://db/book')
        first = native.app_environment(cfg)
        backups = Path(first['LULLOMI_FILES']).parent / 'backups'
        backups.mkdir()
        tools = native.STATE / 'pg-client/bin'
        tools.mkdir(parents=True)
        with patch.object(native.sp, 'run') as run:
            env = native.app_environment(cfg)
        run.assert_not_called()
        self.assertEqual(env['LULLOMI_BACKUPS'], str(backups))
        self.assertIn(str(tools), env['PATH'].split(os.pathsep))


class StartTest(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        tmp = stack.enter_context(tempfile.TemporaryDirectory())
        self.state = Path(tmp)
        self.old = self.state / 'site-a'
        self.release = self.state / 'site-b'
        for name, value in {
            'STATE': self.state, 'CURRENT': self.state / 'current',
            'LISTENER': self.state / 'listener.json', 'LOGS': self.state / 'logs',
        }.items():
            stack.enter_context(patch.object(native, name, value))
        native.CURRENT.write_text('site-a')
        cfg = {'LULLOMI_HTTP_HOST': '127.0.0.1', 'LULLOMI_HTTP_PORT': '8000'}
        self.calls = {}
        for name, value in {
            'config': cfg, 'running': None, 'live': True, 'prepare': self.release,
            'app_environment': {}, 'stop_apps': None, 'launch': None, 'pull': None,
        }.items():
            self.calls[name] = stack.enter_context(patch.object(native, name, return_value=value))
        stack.enter_context(patch.object(native.socket, 'socket'))
        # 构建、拉取和应用进程均已隔离，任何额外命令都属于意外操作。
        stack.enter_context(patch.object(native.sp, 'run', side_effect=AssertionError))
        stack.enter_context(patch.object(native.sp, 'Popen', side_effect=AssertionError))

    def assert_started_latest_source(self):
        self.calls['prepare'].assert_called_once_with(self.old)
        self.calls['launch'].assert_called_once_with(
            self.release, {}, '127.0.0.1', 8000, native.SERVICES
        )
        self.assertEqual(native.CURRENT.read_text(), 'site-b')

    def test_start_uses_latest_source_without_backup_tools(self):
        native.start('start')
        self.assert_started_latest_source()
        self.calls['pull'].assert_not_called()

    def test_start_switches_running_old_source(self):
        self.calls['running'].return_value = 123
        native.LISTENER.write_text(json.dumps(['127.0.0.1', 8000]))
        native.start('start')
        self.assert_started_latest_source()
        self.calls['stop_apps'].assert_called_once()

    def test_update_pulls_before_preparing_source(self):
        operations = Mock()
        for name in ('pull', 'prepare'):
            operations.attach_mock(self.calls[name], name)
        native.start('update')
        self.assertEqual(operations.mock_calls, [call.pull(), call.prepare(self.old)])
        self.assert_started_latest_source()

    def test_running_latest_source_is_reused(self):
        self.calls['running'].return_value = 123
        native.LISTENER.write_text(json.dumps(['127.0.0.1', 8000]))
        self.calls['prepare'].return_value = self.old
        native.start('start')
        self.calls['prepare'].assert_called_once_with(self.old)
        self.calls['stop_apps'].assert_not_called()
        self.calls['launch'].assert_not_called()

    def test_first_start_only_launches_apps(self):
        native.CURRENT.unlink()
        native.start('start')
        self.calls['prepare'].assert_called_once_with(None)
        self.calls['launch'].assert_called_once_with(
            self.release, {}, '127.0.0.1', 8000, native.SERVICES
        )

    def test_restart_reloads_config_and_replaces_live_processes(self):
        self.calls['running'].return_value = 123
        self.calls['prepare'].return_value = self.old
        native.LISTENER.write_text(json.dumps(['127.0.0.1', 8000]))
        native.start('restart')
        self.calls['config'].assert_called_once()
        self.calls['pull'].assert_not_called()
        self.calls['stop_apps'].assert_called_once()
        self.calls['launch'].assert_called_once_with(
            self.old, {}, '127.0.0.1', 8000, native.SERVICES
        )

    def test_update_pull_failure_keeps_original_service(self):
        self.calls['pull'].side_effect = RuntimeError('pull failed')
        with self.assertRaisesRegex(RuntimeError, 'pull failed'):
            native.start('update')
        self.calls['stop_apps'].assert_not_called()
        self.calls['prepare'].assert_not_called()
        self.calls['launch'].assert_not_called()

    def test_stop_only_stops_apps(self):
        native.main('stop')
        self.calls['stop_apps'].assert_called_once()
        for name in ('config', 'app_environment', 'prepare', 'launch', 'pull'):
            self.calls[name].assert_not_called()


class LaunchTest(unittest.TestCase):
    def test_only_api_and_worker_commands(self):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            state = Path(tmp)
            stack.enter_context(patch.object(native, 'STATE', state))
            stack.enter_context(patch.object(native, 'LOGS', state))
            process = Mock(pid=123)
            process.poll.return_value = None
            popen = stack.enter_context(patch.object(native.sp, 'Popen', return_value=process))
            stack.enter_context(patch.object(native.sp, 'run', side_effect=AssertionError))
            stack.enter_context(patch.object(native, 'identity', return_value='stamp'))
            stack.enter_context(patch.object(native, 'live', return_value=True))
            stack.enter_context(patch.object(native.time, 'sleep'))
            native.launch(state, {}, '127.0.0.1', 8000, native.SERVICES)
            self.assertEqual([c.args[0][1:] for c in popen.call_args_list], [
                ['-m', 'uvicorn', 'config.asgi:application', '--host', '127.0.0.1',
                 '--port', '8000', '--no-proxy-headers', '--no-access-log'],
                ['manage.py', 'worker'],
            ])

    def test_only_probe_liveness(self):
        with patch.object(native.http.client, 'HTTPConnection') as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"status":"live"}'
            self.assertTrue(native.live('127.0.0.1', 8000))
            connection.return_value.request.assert_called_once_with(
                'GET', '/api/v1/health/live', headers={'Host': '127.0.0.1'}
            )
            response.status = 503
            self.assertFalse(native.live('127.0.0.1', 8000))

    def test_waits_until_process_identity_is_visible(self):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            state = Path(tmp)
            stack.enter_context(patch.object(native, 'STATE', state))
            stack.enter_context(patch.object(native, 'LOGS', state))
            process = Mock(pid=123)
            process.poll.return_value = None
            stack.enter_context(patch.object(native.sp, 'Popen', return_value=process))
            stack.enter_context(patch.object(native, 'identity', side_effect=[None, 'stamp']))
            stack.enter_context(patch.object(native, 'live', return_value=True))
            stack.enter_context(patch.object(native.time, 'sleep'))
            native.launch(state / 'site-b', {}, '127.0.0.1', 8000, ('api',))
            self.assertEqual((state / 'api.pid').read_text(), '123')
            self.assertEqual((state / 'api.identity').read_text(), 'stamp')
            process.terminate.assert_not_called()


os.umask(0o077)
unittest.main()
PY
