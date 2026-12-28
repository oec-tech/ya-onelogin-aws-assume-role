#! /usr/bin/env python
# -*- coding: utf-8 -*-

"""Unit tests for saving the OneLogin password in the system keyring."""

import os
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from aws_assume_role import aws_assume_role  # noqa: E402


def _options(**kwargs):
    values = dict(keychain_service='onelogin', keychain_account=None, save_password=False)
    values.update(kwargs)
    return SimpleNamespace(**values)


class SavePasswordToKeyringTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(aws_assume_role, 'keyring')
        self.keyring = patcher.start()
        self.addCleanup(patcher.stop)

    def _save(self, options, password, keyring_password, answer=None):
        with mock.patch.object(aws_assume_role.ui, 'confirm', return_value=answer == 'y') as ask, \
                redirect_stdout(StringIO()):
            aws_assume_role.save_password_to_keyring(options, 'jane@example.com', password, keyring_password)
        return ask

    def test_asks_before_saving_a_typed_password(self):
        ask = self._save(_options(), 'pw', None, answer='y')

        ask.assert_called_once()
        self.keyring.set_password.assert_called_once_with('onelogin', 'jane', 'pw')

    def test_does_not_save_when_declined(self):
        self._save(_options(), 'pw', None, answer='n')

        self.keyring.set_password.assert_not_called()

    def test_save_password_saves_without_asking(self):
        ask = self._save(_options(save_password=True, keychain_account='me'), 'pw', None)

        ask.assert_not_called()
        self.keyring.set_password.assert_called_once_with('onelogin', 'me', 'pw')

    def test_updates_a_wrong_saved_password(self):
        ask = self._save(_options(), 'new', 'old')

        ask.assert_not_called()
        self.keyring.set_password.assert_called_once_with('onelogin', 'jane', 'new')

    def test_leaves_a_correct_saved_password_alone(self):
        self._save(_options(), 'pw', 'pw')

        self.keyring.set_password.assert_not_called()

    def test_does_nothing_without_a_keyring_service(self):
        self._save(_options(keychain_service=None), 'pw', None)

        self.keyring.set_password.assert_not_called()


class AskPasswordTest(unittest.TestCase):
    """Which password assume_role logs in with, and what it saves afterwards."""

    def _run(self, saved, **kwargs):
        options = aws_assume_role.get_options(['--onelogin-username', 'jane@example.com', '-a', '123456', '-d', 'my-company'])
        vars(options).update(keychain_service='onelogin', keychain_account=None, save_password=True)
        vars(options).update(kwargs)

        def log_in(client, username, password, app_id, subdomain, *args, **kw):
            return {'saml_response': '', 'mfa_verify_info': None, 'username_or_email': username,
                    'password': password, 'onelogin_subdomain': subdomain}
        with mock.patch.multiple(aws_assume_role, keyring=mock.DEFAULT, get_client=mock.DEFAULT,
                                 get_attributes=mock.Mock(side_effect=SystemExit)) as mocks, \
                mock.patch.object(aws_assume_role, 'get_saml_response', side_effect=log_in) as saml, \
                mock.patch.object(aws_assume_role, 'get_data_from_cache') as cache, \
                mock.patch.object(aws_assume_role, 'write_data_to_cache'), \
                mock.patch.object(aws_assume_role.ui, 'ask_password', return_value='typed') as ask, \
                redirect_stdout(StringIO()):
            mocks['keyring'].get_password.return_value = saved
            with self.assertRaises(SystemExit):
                aws_assume_role.assume_role(options)
        cache.assert_not_called()
        return saml.call_args.args[2], ask, mocks['keyring'].set_password

    def test_uses_the_saved_password_by_default(self):
        used, ask, save = self._run('saved')

        self.assertEqual(used, 'saved')
        ask.assert_not_called()
        save.assert_not_called()

    def test_ask_password_replaces_the_saved_one(self):
        used, ask, save = self._run('saved', ask_password=True, save_password=False)

        self.assertEqual(used, 'typed')
        ask.assert_called_once()
        save.assert_called_once_with('onelogin', 'jane', 'typed')

    def test_ask_password_wins_over_a_configured_password(self):
        used, _, save = self._run('saved', ask_password=True, password='configured')

        self.assertEqual(used, 'typed')
        save.assert_called_once_with('onelogin', 'jane', 'typed')

    def test_ask_password_skips_the_cached_login(self):
        self.assertEqual(self._run('saved', ask_password=True, cache_saml=True)[0], 'typed')

    def test_ask_password_without_a_keyring_saves_nothing(self):
        used, _, save = self._run(None, ask_password=True, save_password=False, keychain_service=None)

        self.assertEqual(used, 'typed')
        save.assert_not_called()


if __name__ == '__main__':
    unittest.main()
