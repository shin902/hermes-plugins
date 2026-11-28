import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('rss_v3',ROOT/'__init__.py',submodule_search_locations=[str(ROOT)])
pkg=importlib.util.module_from_spec(spec)
sys.modules['rss_v3']=pkg
spec.loader.exec_module(pkg)
from rss_v3 import runtime as r
from rss_v3 import cli, rss_publish, settings as rss_settings

ITEM={'id':'new','url':'https://example.com/new','title':'New','published':'today','description':'Actual fixture'}
FEED='https://example.com/feed'
RSS=rss_settings.RAW_RSS_DIR
SAVED=f'{RSS}/2026-11/rss-0123456789ab.md'
ITEM2={'id':'next','url':'https://example.com/next','title':'Next','published':'today','description':'Second fixture'}
TEXT='検証済みの記事について説明します。出典と元の記事URLはこちらです。 https://example.com/new'
SOURCE=Path(os.environ.get('PERSONAL_CONTEXT_ROOT','/home/shi/Documents/obsidian-2/personal-context'))/'scripts/rss_to_raw.py'

class StateTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.home=Path(self.directory.name)
        profile = patch('hermes_constants.get_hermes_home', return_value=self.home)
        profile.start()
        self.addCleanup(profile.stop)
        self.path=self.home/'cron/rss-monitor/job.json'
        r.write(self.path,r.initial(FEED,[]))
        self.target=f'personal-context:{self.home}/personal-context'
        (self.home/'personal-context'/SAVED).parent.mkdir(parents=True)
        (self.home/'personal-context'/SAVED).write_text('saved')
    def pending(self):
        with patch.object(r,'fetch_feed',return_value=[ITEM]):
            self.assertTrue(r.collect('job',FEED)['ok'])
        return json.loads(r.prepare('job'))['batch_id']
    def saver(self,target,entry):
        return r.Saved(SAVED)
    def test_no_items_is_stable_and_no_fetch_in_monitor(self):
        with patch.object(r,'fetch_feed',side_effect=AssertionError('must not fetch')):
            self.assertEqual(r.prepare('job'),r.EMPTY_OUTPUT)
            self.assertEqual(r.prepare('job'),r.EMPTY_OUTPUT)
    def test_retry_nonce_preserves_batch_after_pre_agent_snapshot(self):
        batch=self.pending()
        first=r.read(self.path)['output']
        second=r.prepare('job')
        self.assertNotEqual(first,second)
        self.assertEqual(json.loads(second)['batch_id'],batch)
        self.assertEqual(json.loads(second)['items'],[ITEM])
    def test_success_ack_idempotence_and_stable_monitor(self):
        batch=self.pending()
        output=r.read(self.path)['output']
        saves=[]
        def save(*args):
            saves.append(args)
            self.assertEqual(r.read(self.path)['current']['status'],'sending')
            return r.Saved(SAVED)
        result=r.publish('job','execution',batch,TEXT,self.target,saver=save)
        self.assertEqual(result['message_ids'],[SAVED])
        state=r.read(self.path)
        self.assertIsNone(state['current'])
        self.assertEqual(state['last_delivery']['batch_id'],batch)
        self.assertEqual(state['last_delivery']['status'],'delivered')
        self.assertEqual(r.prepare('job'),output)
        self.assertTrue(r.publish('job','execution',batch,TEXT,self.target,saver=save)['already_delivered'])
        self.assertEqual(len(saves),1)
    def test_entry_matches_personal_context_metadata_format(self):
        batch=self.pending()
        seen={}
        def save(target,entry):
            seen.update(target=target,entry=entry)
            return r.Saved(SAVED)
        r.publish('job','execution',batch,TEXT,self.target,saver=save)
        self.assertEqual(seen['target'],self.target)
        self.assertEqual(seen['entry'],{'url':ITEM['url'],'feed':FEED,'title':'New','published':'today',
            'excerpt':'Actual fixture','summary':TEXT,'summary_by':'hermes cron job'})
    def test_cron_job_name_is_used_for_feed_and_attribution(self):
        (self.home/'cron/jobs.json').write_text(json.dumps({'jobs':[{'id':'job','name':'テスト RSS要約'}]}))
        batch=self.pending()
        seen={}
        r.publish('job','execution',batch,TEXT,self.target,
                  saver=lambda target,entry: seen.update(entry=entry) or r.Saved(SAVED))
        self.assertEqual(seen['entry']['feed'],f'テスト RSS要約 ({FEED})')
        self.assertEqual(seen['entry']['summary_by'],'hermes cron job (テスト RSS要約)')
    def test_unreadable_jobs_file_falls_back_to_feed_url(self):
        (self.home/'cron/jobs.json').write_text('{not json')
        batch=self.pending()
        seen={}
        r.publish('job','execution',batch,TEXT,self.target,
                  saver=lambda target,entry: seen.update(entry=entry) or r.Saved(SAVED))
        self.assertEqual(seen['entry']['feed'],FEED)
        self.assertEqual(seen['entry']['summary_by'],'hermes cron job')
    def test_excerpt_is_collapsed_and_truncated_at_300_characters(self):
        self.assertEqual(r.excerpt('  a\n\nb  '),'a b')
        self.assertEqual(r.excerpt('x'*300),'x'*300)
        self.assertEqual(r.excerpt('x'*301),'x'*300+'…')
    def test_failed_save_returns_the_batch_to_ready_and_retries(self):
        batch=self.pending()
        failed=json.loads(r.read(self.path)['output'])
        with self.assertRaises(OSError):
            r.publish('job','execution',batch,TEXT,self.target,
                      saver=lambda *args: (_ for _ in ()).throw(OSError('sink offline')))
        current=r.read(self.path)['current']
        self.assertEqual(current['status'],'ready')
        self.assertEqual(set(current),{'batch_id','status','items','last_error'})
        self.assertIn('sink offline',current['last_error'])
        retried=json.loads(r.prepare('job'))
        self.assertEqual(retried['batch_id'],batch)
        self.assertEqual(retried['items'],[ITEM])
        self.assertNotEqual(retried['attempt'],failed['attempt'])
        result=r.publish('job','execution',batch,TEXT,self.target,saver=self.saver)
        self.assertTrue(result['success'])
        state=r.read(self.path)
        self.assertIsNone(state['current'])
        self.assertNotIn('last_error',state['last_delivery'])
        self.assertEqual(json.loads(r.prepare('job'))['batch_id'],batch)  # delivered snapshot stays stable
    def test_repeated_failures_never_stall_the_feed(self):
        batch=self.pending()
        for _ in range(3):
            with self.assertRaises(OSError):
                r.publish('job','execution',batch,TEXT,self.target,
                          saver=lambda *args: (_ for _ in ()).throw(OSError('sink offline')))
            current=r.read(self.path)['current']
            self.assertEqual(current['status'],'ready')
            self.assertNotIn('failures',current)
            output=json.loads(r.prepare('job'))
            self.assertEqual((output['batch_id'],output['items']),(batch,[ITEM]))
        self.assertTrue(r.publish('job','execution',batch,TEXT,self.target,saver=self.saver)['success'])
        self.assertIsNone(r.read(self.path)['current'])
    def test_retry_after_failure_saves_one_file_only(self):
        batch=self.pending()
        with self.assertRaises(OSError):
            r.publish('job','execution',batch,TEXT,self.target,
                      saver=lambda *args: (_ for _ in ()).throw(OSError('sink offline')))
        r.prepare('job')
        entries=[]
        def save(target,entry):
            entries.append(entry['url'])
            return r.Saved(SAVED)
        r.publish('job','execution',batch,TEXT,self.target,saver=save)
        self.assertEqual(entries,[ITEM['url']])
    def test_unconfirmed_save_paths_do_not_ack_and_stay_retryable(self):
        for saved in [f'{RSS}/2026-11/not-a-file.md',f'/abs/{RSS}/2026-11/rss-0123456789ab.md',True,None]:
            with self.subTest(saved=saved):
                r.write(self.path,r.initial(FEED,[]))
                batch=self.pending()
                with self.assertRaises(RuntimeError):
                    r.publish('job','execution',batch,TEXT,self.target,saver=lambda *args: (saved,None))
                current=r.read(self.path)['current']
                self.assertEqual(current['status'],'ready')
                self.assertIn('not confirmed',current['last_error'])
                self.assertEqual(json.loads(r.prepare('job'))['batch_id'],batch)
                self.assertTrue(r.publish('job','execution',batch,TEXT,self.target,saver=self.saver)['success'])
    def test_bad_summary_has_no_archive_side_effect(self):
        batch=self.pending()
        for text in ['missing original URL but long enough summary content',TEXT+' MEDIA:/secret',TEXT+' @everyone']:
            with self.assertRaises(ValueError):
                r.publish('job','execution',batch,text,self.target,saver=lambda *args: self.fail('must not save'))
        self.assertEqual(r.read(self.path)['current']['status'],'ready')
    def test_non_personal_context_target_is_rejected(self):
        batch=self.pending()
        for target in ['discord:123:456','personal-context:relative/path','https://example.com']:
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    r.publish('job','execution',batch,TEXT,target,saver=lambda *args: self.fail('must not save'))
        self.assertEqual(r.read(self.path)['current']['status'],'ready')
    def test_collection_failure_preserves_article_state_and_outage_policy(self):
        self.pending()
        before=self.path.read_bytes()
        with patch.object(r,'fetch_feed',side_effect=r.TransientFetchError('HTTP 404')) as fetch:
            self.assertFalse(r.collect('job',FEED,now=100)['alert'])
            self.assertTrue(r.collect('job',FEED,now=10900)['alert'])
            self.assertFalse(r.collect('job',FEED,now=20000)['alert'])
            self.assertEqual(fetch.call_count,3)
        self.assertEqual(before,self.path.read_bytes())
        with patch.object(r,'fetch_feed',return_value=[ITEM]):r.collect('job',FEED)
        self.assertEqual(json.loads(self.path.with_name('job-health.json').read_text())['status'],'ok')
    def test_tool_uses_current_execution_not_user_target(self):
        from types import SimpleNamespace
        class Context:
            run=None
            def current_cron_execution(self): return self.run
            def register_tool(self,**kwargs): self.handler=kwargs['handler']
            def register_cli_command(self,*args): pass
        ctx=Context()
        with patch.object(rss_publish,'settings',return_value=({'job':FEED},{'job':self.target})), patch.object(r,'publish',return_value={'success':True}) as publish:
            pkg.register(ctx)
            self.assertFalse(json.loads(ctx.handler({'batch_id':'any','summary':TEXT}))['success'])
            ctx.run=SimpleNamespace(job_id='other',execution_id='e')
            self.assertFalse(json.loads(ctx.handler({'batch_id':'any','summary':TEXT}))['success'])
            publish.assert_not_called()
            ctx.run=SimpleNamespace(job_id='job',execution_id='e')
            self.assertTrue(json.loads(ctx.handler({'batch_id':'any','summary':TEXT,'target':'evil'}))['success'])
            self.assertEqual(publish.call_args.args[-1],self.target)
    def test_malformed_state_and_non_string_receipt_are_rejected(self):
        state=r.read(self.path)
        state['pending']=[{'id':'new','url':1}]
        r.write(self.path,state)
        with self.assertRaises(ValueError):r.prepare('job')
        r.write(self.path,r.initial(FEED,[]))
        batch=self.pending()
        with self.assertRaises(RuntimeError):r.publish('job','e',batch,TEXT,self.target,saver=lambda *a:(True,None))
        self.assertEqual(r.read(self.path)['current']['status'],'ready')
    def test_outage_alert_is_recorded_and_surfaces_native_failure(self):
        r.write(self.path.with_name('job-health.json'),{'status':'fetch_failed','outage':{'first_failure_at':1,'failures':4,'alert_attempted':False}})
        with patch.object(cli,'settings',return_value=({'job':FEED},{'job':self.target})), patch.object(r,'fetch_feed',side_effect=r.TransientFetchError('HTTP 404')):
            self.assertEqual(cli.collect_all(None),1)
        health=json.loads(self.path.with_name('job-health.json').read_text())
        self.assertTrue(health['outage']['alert_attempted'])
        self.assertEqual(health['outage']['notification'],{'status':'unknown','error':'Outage alert has no transport'})
    def test_monitor_cli_prepares_current_profile_without_fetching(self):
        from types import SimpleNamespace
        from rss_v3 import monitor
        with patch.object(cli,'settings',return_value=({'job':FEED},{'job':self.target})),patch.object(r,'prepare',return_value=r.EMPTY_OUTPUT) as prepare,patch.object(monitor,'fetch_feed',side_effect=AssertionError('must not fetch')),patch('sys.stdout',new_callable=io.StringIO) as output:
            self.assertEqual(cli.handle(SimpleNamespace(job_id='job')), 0)
            prepare.assert_called_once_with('job')
            self.assertEqual(output.getvalue().strip(),r.EMPTY_OUTPUT)
    def test_diagnostics_remove_credentials_and_error_body(self):
        from rss_v3 import monitor
        path=self.home/'test.jsonl'
        monitor.record_fetch(path,{'source_url':'https://user:password@example.com/feed?token=secret&channel_id=public','body_excerpt':'secrets'})
        data=json.loads(path.read_text())
        self.assertNotIn('body_excerpt',data)
        self.assertNotIn('password',data['source_url'])
        self.assertNotIn('secret',data['source_url'])
        self.assertIn('channel_id=public',data['source_url'])
    def test_profile_configs_and_runtime_state_are_isolated(self):
        homes = {name: self.home / name for name in ('my-dot', 'note-writing')}
        for name, profile_home in homes.items():
            config = profile_home / 'plugin-config/rss-monitor'
            config.mkdir(parents=True)
            (config / 'feeds.json').write_text(json.dumps({name: f'https://{name}.example/feed'}))
            (config / 'delivery.json').write_text(json.dumps({name: f'personal-context:/srv/{name}'}))
            (config / 'policies.json').write_text(json.dumps({name: {
                'exclude_youtube_shorts': True}}))
            path = profile_home / 'cron/rss-monitor' / f'{name}.json'
            state = r.initial(f'https://{name}.example/feed', [])
            state['pending'] = [dict(ITEM, id=f'{name}-{n}', url=f'https://example.com/{name}/{n}')
                                for n in range(2)]
            r.write(path, state)

        for name, profile_home in homes.items():
            with patch('hermes_constants.get_hermes_home', return_value=profile_home):
                feeds, targets = rss_settings.settings()
                self.assertEqual(set(feeds), {name})
                self.assertEqual(set(targets), {name})
                self.assertTrue(r.excludes_shorts(name))
                self.assertFalse(r.excludes_shorts('other'))
                output = json.loads(r.prepare(name))
                self.assertEqual(len(output['items']), 1)
                self.assertTrue((profile_home / 'cron/rss-monitor' / f'{name}.json').exists())
                self.assertFalse((homes['note-writing' if name == 'my-dot' else 'my-dot']
                                  / 'cron/rss-monitor' / f'{name}.json').exists())

    def test_one_article_at_a_time_preserves_order_and_retries(self):
        items = [dict(ITEM, id=str(n), url=f'https://example.com/{n}') for n in range(6)]
        state = r.read(self.path)
        state['pending'] = items.copy()
        r.write(self.path, state)
        for index, item in enumerate(items):
            output = json.loads(r.prepare('job'))
            self.assertEqual(output['items'], [item])
            self.assertEqual(json.loads(r.prepare('job'))['batch_id'], output['batch_id'])
            self.assertEqual(r.read(self.path)['pending'], items[index + 1:])
            r.publish('job', 'execution', output['batch_id'],
                      'Verified article summary and original source: ' + item['url'],
                      self.target, saver=self.saver)

    def test_current_profile_supplies_both_state_and_shorts_policy(self):
        from inspect import signature
        from rss_v3 import monitor
        self.assertFalse(hasattr(monitor, 'run_monitor'))
        for function in (r.locked, r.collect, r.prepare, r.publish):
            self.assertNotIn('home', signature(function).parameters)
        short = dict(ITEM, url='https://www.youtube.com/shorts/new')
        for exclude in (True, False):
            profile_home = self.home / str(exclude)
            config = profile_home / 'plugin-config/rss-monitor'
            config.mkdir(parents=True)
            (config / 'policies.json').write_text(json.dumps({
                'job': {'exclude_youtube_shorts': exclude}}))
            path = profile_home / 'cron/rss-monitor/job.json'
            state = r.initial(FEED, [])
            state['pending'] = [short]
            r.write(path, state)
            with patch('hermes_constants.get_hermes_home', return_value=profile_home):
                output = json.loads(r.prepare('job'))
                self.assertEqual(output['items'], [] if exclude else [short])
                if not exclude:
                    self.assertTrue(r.publish('job', 'execution', output['batch_id'],
                        'Verified summary and original source: ' + short['url'],
                        self.target, saver=self.saver)['success'])
            self.assertEqual(r.read(path).get('policy_exclusions', {}).get('new') is not None, exclude)

    def test_legacy_unknown_or_sending_batch_is_normalised_and_retried(self):
        for status in ('unknown','sending'):
            with self.subTest(status=status):
                r.write(self.path,r.initial(FEED,[]))
                batch=self.pending()
                state=r.read(self.path)
                state['current'].update(status=status,execution_id='old',target=self.target,
                                        summary_hash='a'*64,message_ids=[],sending_started_at=1)
                r.write(self.path,state)
                output=json.loads(r.prepare('job'))
                self.assertEqual((output['batch_id'],output['items']),(batch,[ITEM]))
                current=r.read(self.path)['current']
                self.assertEqual(current['status'],'ready')
                self.assertFalse({'execution_id','target','summary_hash','message_ids','sending_started_at'} & set(current))
                self.assertTrue(r.publish('job','execution',batch,TEXT,self.target,saver=self.saver)['success'])
                self.assertIsNone(r.read(self.path)['current'])
    def test_legacy_ready_batch_is_split_without_losing_articles(self):
        items = [dict(ITEM, id=str(n), url=f'https://example.com/{n}') for n in range(3)]
        state = r.read(self.path)
        old_id = 'a' * 32
        state['current'] = {'batch_id': old_id, 'status': 'ready', 'items': items[:2]}
        state['pending'] = items[2:]
        r.write(self.path, state)
        with self.assertRaises(ValueError):
            r.publish('job', 'execution', old_id, TEXT, self.target,
                      saver=lambda *args: self.fail('must not save multiple articles'))
        output = json.loads(r.prepare('job'))
        self.assertEqual(output['items'], items[:1])
        self.assertNotEqual(output['batch_id'], old_id)
        self.assertEqual(r.read(self.path)['pending'], items[1:])
        with self.assertRaises(ValueError):
            r.publish('job', 'execution', old_id, TEXT, self.target,
                      saver=lambda *args: self.fail('must not save stale batch'))


@unittest.skipUnless(SOURCE.is_file(), f'personal-context converter not found: {SOURCE}')
class ArchiveTests(unittest.TestCase):
    """Real rss_to_raw.py in a throwaway checkout; never touches the live repository."""
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        base=Path(self.directory.name)
        self.home=base/'home'
        (self.home/'cron').mkdir(parents=True)
        (self.home/'cron/jobs.json').write_text(json.dumps({'jobs':[{'id':'job','name':'テスト RSS要約'}]}))
        profile=patch('hermes_constants.get_hermes_home',return_value=self.home)
        profile.start()
        self.addCleanup(profile.stop)
        self.root=base/'personal-context'
        (self.root/'scripts').mkdir(parents=True)
        shutil.copy2(SOURCE,self.root/'scripts/rss_to_raw.py')
        self.git('init','-q')
        self.git('config','user.name','test')
        self.git('config','user.email','test@example.com')
        self.git('commit','-q','--allow-empty','-m','init')
        self.target=f'personal-context:{self.root}'
        self.path=self.home/'cron/rss-monitor/job.json'
        r.write(self.path,r.initial(FEED,[]))
    def git(self,*args):
        return subprocess.run(['git','-C',str(self.root),*args],capture_output=True,text=True,check=True)
    def commits(self):
        return int(self.git('rev-list','--count','HEAD').stdout)
    def pending(self,item=ITEM):
        with patch.object(r,'fetch_feed',return_value=[item]):
            self.assertTrue(r.collect('job',FEED)['ok'])
        return json.loads(r.prepare('job'))['batch_id']
    def reject_commits(self):
        hook=self.root/'.git/hooks/pre-commit'
        hook.write_text('#!/bin/sh\necho rejected >&2\nexit 1\n')
        hook.chmod(0o755)
        return hook
    def test_saves_article_and_acks_after_confirmed_commit(self):
        batch=self.pending()
        before=self.commits()
        result=r.publish('job','execution',batch,TEXT,self.target)
        self.assertTrue(result['success'])
        saved=result['message_ids'][0]
        self.assertTrue(r.SAVED_PATH.fullmatch(saved),saved)
        text=(self.root/saved).read_text()
        self.assertIn('url: "https://example.com/new"',text)
        self.assertIn('feed: "テスト RSS要約 (https://example.com/feed)"',text)
        self.assertIn('title: "New"',text)
        self.assertIn('summary_by: "hermes cron job (テスト RSS要約)"',text)
        self.assertIn('## 抜粋\n\nActual fixture',text)
        self.assertIn('## 要約（AI: hermes cron job (テスト RSS要約)）',text)
        self.assertIn(TEXT,text)
        self.assertEqual(self.commits(),before+1)
        state=r.read(self.path)
        self.assertIsNone(state['current'])
        self.assertEqual(state['last_delivery']['message_ids'],[saved])
        self.assertNotIn('last_commit_error',state)
    def test_existing_file_is_confirmed_without_rewrite_or_commit(self):
        batch=self.pending()
        saved=r.publish('job','execution',batch,TEXT,self.target)['message_ids'][0]
        content=(self.root/saved).read_bytes()
        before=self.commits()
        r.write(self.path,r.initial(FEED,[]))
        again=self.pending()
        result=r.publish('job','execution',again,TEXT,self.target)
        self.assertEqual(result['message_ids'],[saved])
        self.assertEqual((self.root/saved).read_bytes(),content)
        self.assertEqual(self.commits(),before)
        self.assertIsNone(r.read(self.path)['current'])
    def test_failed_save_is_retried_without_duplicates(self):
        script=self.root/'scripts/rss_to_raw.py'
        good=script.read_bytes()
        script.write_text('import sys' + chr(10) + 'sys.exit(3)' + chr(10))
        batch=self.pending()
        before=self.commits()
        with self.assertRaises(RuntimeError):
            r.publish('job','execution',batch,TEXT,self.target)
        current=r.read(self.path)['current']
        self.assertEqual(current['status'],'ready')
        self.assertIn('not saved',current['last_error'])
        self.assertFalse(list((self.root/RSS).rglob('*.md')))
        script.write_bytes(good)
        self.assertEqual(json.loads(r.prepare('job'))['batch_id'],batch)
        saved=r.publish('job','execution',batch,TEXT,self.target)['message_ids'][0]
        self.assertEqual([p.resolve() for p in (self.root/RSS).rglob('*.md')],[(self.root/saved).resolve()])
        self.assertEqual(self.commits(),before+1)
    def test_rejected_commit_still_acknowledges_the_saved_file(self):
        self.reject_commits()
        batch=self.pending()
        before=self.commits()
        result=r.publish('job','execution',batch,TEXT,self.target)
        self.assertTrue(result['success'])
        saved=result['message_ids'][0]
        self.assertTrue((self.root/saved).is_file())
        self.assertEqual(self.commits(),before)
        state=r.read(self.path)
        self.assertIsNone(state['current'])
        self.assertEqual(state['last_delivery']['message_ids'],[saved])
        self.assertIn('rejected',state['last_commit_error'])
        self.assertTrue(r.publish('job','execution',batch,TEXT,self.target)['already_delivered'])
    def test_retried_save_commits_the_leftover_file(self):
        hook=self.reject_commits()
        saved=r.publish('job','execution',self.pending(),TEXT,self.target)['message_ids'][0]
        before=self.commits()
        hook.unlink()
        state=r.read(self.path)
        state['pending']=[ITEM]
        r.write(self.path,state)
        again=json.loads(r.prepare('job'))['batch_id']
        self.assertEqual(r.publish('job','execution',again,TEXT,self.target)['message_ids'],[saved])
        self.assertEqual(self.commits(),before+1)
        self.assertIn(saved,self.git('ls-files',RSS).stdout.split())
        self.assertNotIn('last_commit_error',r.read(self.path))
    def test_next_article_commits_leftovers_in_one_commit(self):
        hook=self.reject_commits()
        first=r.publish('job','execution',self.pending(),TEXT,self.target)['message_ids'][0]
        before=self.commits()
        hook.unlink()
        text='Verified summary and original source: '+ITEM2['url']
        second=r.publish('job','execution',self.pending(ITEM2),text,self.target)['message_ids'][0]
        tracked=self.git('ls-files',RSS).stdout.split()
        self.assertIn(first,tracked)
        self.assertIn(second,tracked)
        self.assertEqual(self.commits(),before+1)
        self.assertNotIn('last_commit_error',r.read(self.path))

if __name__=='__main__':unittest.main(verbosity=2)
