import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from limites_ia import coord_chat


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.session = 'f4a7c6c4-063b-4ecb-bed2-128cb8a33569'

    def test_topic_can_be_shared_across_sessions(self):
        title = coord_chat.topic_title('Conteo y suma')
        self.assertEqual(title, 'Coordinador: Conteo y suma')
        self.assertEqual(coord_chat.topic_title(title), title)
        with tempfile.TemporaryDirectory() as root:
            plan = Path(root) / 'plan.md'
            plan.write_text('# Conteo y suma\n\n## T1: Contar\n', encoding='utf-8')
            self.assertEqual(coord_chat.topic_title(plan=plan), title)

    def test_uses_only_the_launching_agents_session(self):
        with patch.dict(os.environ, {'CODEX_THREAD_ID': self.session}, clear=True):
            self.assertEqual(coord_chat.origin_id(agent='codex'), self.session)
            self.assertIsNone(coord_chat.origin_id(agent='claude'))
            self.assertEqual(coord_chat.origin_id(self.session, agent='claude'), self.session)

    def test_resume_command_treats_project_as_literal(self):
        project = str(Path.cwd() / "O'Brien [$x]")
        chat = coord_chat.from_metadata({'cwd': project, 'session_id': self.session})
        self.assertEqual(coord_chat.resume_command('codex', chat),
                         f"Set-Location -LiteralPath '{project.replace("'", "''")}'; "
                         f"if ($?) {{ codex resume {self.session} }}")
        self.assertEqual(coord_chat.uri('codex', self.session), 'codex://threads/'+self.session)

    def test_invalid_ids_cannot_become_links_or_shell_commands(self):
        bad = 'nope; echo $anything'
        self.assertIsNone(coord_chat.uri('codex', bad))
        self.assertIsNone(coord_chat.resume_command('antigravity', coord_chat.Chat(session=bad)))
        self.assertIsNone(coord_chat.from_metadata({'cwd': 'relative', 'origin_chat': bad}).origin)

    def test_open_cli_passes_only_resume_arguments_and_the_project(self):
        project = str(Path.cwd() / "O'Brien [$x]")
        chat = coord_chat.Chat(project, session=self.session)
        with patch.object(coord_chat.shutil, 'which', return_value='claude.exe'), \
             patch.object(coord_chat.subprocess, 'Popen') as launch:
            coord_chat.open_cli('claude', chat)
        self.assertEqual(launch.call_args.args, (('claude.exe', '--resume', self.session),))
        self.assertEqual(launch.call_args.kwargs['cwd'], project)
