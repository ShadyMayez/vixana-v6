"""Narrow Science R16 portability and freshness regressions."""
import os
from unittest import TestCase, SkipTest, mock

from . import test_r30_release_engineering as r15


class ACLPortabilityTests(TestCase):
    def fixture(self):
        test = r15.PipelineTests('test_custody_policy_observation_and_acl_drift')
        test.setUp()
        self.addCleanup(test.doCleanups)
        return test

    def test_missing_setfacl_is_explicit_skip(self):
        test = self.fixture()
        with mock.patch.object(r15.shutil, 'which', return_value=None):
            with self.assertRaisesRegex(SkipTest, 'setfacl unavailable'):
                test.test_custody_policy_observation_and_acl_drift()

    def test_unexecutable_setfacl_is_explicit_skip(self):
        test = self.fixture()
        real_run = r15.subprocess.run
        def deny_acl(args, *extra, **kwargs):
            if args and args[0] == 'setfacl':
                raise PermissionError('synthetic executable denial')
            return real_run(args, *extra, **kwargs)
        with mock.patch.object(r15.shutil, 'which', return_value='/usr/bin/setfacl'), \
             mock.patch.object(r15.subprocess, 'run', side_effect=deny_acl):
            with self.assertRaisesRegex(SkipTest, 'setfacl cannot execute'):
                test.test_custody_policy_observation_and_acl_drift()

    def test_acl_unsupported_is_explicit_skip(self):
        test = self.fixture()
        real_run = r15.subprocess.run
        def unavailable_acl(args, *extra, **kwargs):
            if args and args[0] == 'setfacl':
                return mock.Mock(returncode=1, stderr='Operation not supported')
            return real_run(args, *extra, **kwargs)
        with mock.patch.object(r15.shutil, 'which', return_value='/usr/bin/setfacl'), \
             mock.patch.object(r15.subprocess, 'run', side_effect=unavailable_acl):
            with self.assertRaisesRegex(SkipTest, 'filesystem ACL unavailable'):
                test.test_custody_policy_observation_and_acl_drift()
