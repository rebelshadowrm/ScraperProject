"""The operator CLI distinguishes accepted v2 proposals from actual review work."""
import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common.organizer_source import Fetcher
from common.organizer_store import OrganizerStore
from scripts.organizer_refresh import main
import test_organizer_profile_proposals as fixtures


class OrganizerCliTests(unittest.TestCase):
    def run_refresh(self, *, version=2, contacts_allowed=True, include_identity=False, verified=True):
        fixture=fixtures.ProposalTests();fixture.setUp()
        plan=copy.deepcopy(fixture.plan)
        plan['observation_version']=version
        plan['permission']['public_contacts']=contacts_allowed
        plan['authority']['profileDetails']='automatic'
        plan['recipe_status']='verified' if verified else 'review'
        page=copy.deepcopy(fixture.page)
        page['rules']={'description':{'selector':'h1'}}
        if not include_identity:page['review_rules'].pop('organization_name')
        plan['pages']=[page]
        with tempfile.TemporaryDirectory() as directory:
            state=Path(directory)/'state.sqlite3';report=Path(directory)/'report.json'
            store=OrganizerStore(state);store.register([plan]);store.close()
            def fetcher(store,**kwargs):
                def request(url,headers,timeout):
                    return (200,{},b'User-agent: *\nAllow: /') if url.endswith('/robots.txt') else (200,{'content-type':'text/html'},fixtures.HTML.encode())
                result=Fetcher(store,request=request,**kwargs);result.domain_delay=0
                return result
            with patch('common.organizer_refresh.Fetcher',side_effect=fetcher),contextlib.redirect_stdout(io.StringIO()):
                code=main(['backfill','--state',str(state),'--report',str(report),'--limit','1'])
            result=json.loads(report.read_text(encoding='utf-8'))
            store=OrganizerStore(state)
            try:observations=[json.loads(row['envelope']) for row in store.pending()]
            finally:store.close()
            return code,result,observations

    def test_verified_v2_contacts_and_links_succeed_without_pending_review_exit(self):
        code,result,observations=self.run_refresh()
        self.assertEqual(code,0)
        self.assertEqual(result['profile_proposal_reviews'],0)
        self.assertEqual(len(result['profile_proposals']),3)
        self.assertEqual(len(observations),1)
        self.assertTrue(next(fact for fact in observations[0]['field_candidates'] if fact['field_key']=='profileDetails')['value']['contacts'])

    def test_identity_and_disallowed_contacts_still_require_review_while_links_progress(self):
        for options in [dict(include_identity=True),dict(contacts_allowed=False)]:
            code,result,observations=self.run_refresh(**options)
            self.assertEqual(code,1)
            self.assertEqual(result['profile_proposal_reviews'],1)
            group=next(fact for fact in observations[0]['field_candidates'] if fact['field_key']=='profileDetails')['value']
            self.assertTrue(group['sourceLinks'])
            if options.get('contacts_allowed') is False:self.assertNotIn('contacts',group)

    def test_v1_and_unverified_recipes_keep_their_review_exit(self):
        for options in [dict(version=1),dict(verified=False)]:
            code,result,_=self.run_refresh(**options)
            self.assertEqual(code,1)
            self.assertEqual(result['profile_proposal_reviews'],3)


if __name__=='__main__':unittest.main()
