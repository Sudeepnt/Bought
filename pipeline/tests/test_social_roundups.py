import json,sqlite3
from datetime import datetime,timezone,timedelta
import pytest
from pipeline.social import brand,compose,store,run,platforms
from pipeline.community import CHANNELS, DiscordCommunity

NOW=datetime(2026,12,26,6,tzinfo=timezone.utc)

@pytest.fixture
def desk():
 d=sqlite3.connect(':memory:');d.row_factory=sqlite3.Row;store.migrate(d);return d


def paper():
 stories=[dict(uid=str(i),t=f'Company {i} news',src=['Source',f'https://source.test/{i}']) for i in range(50)]
 videos=[dict(title=f'Topic {j}',video=f'issues/2026-12-26/shot-{j}.mp4',playback=f'issues/2026-12-26/shot-{j}-1080p.mp4',poster=f'issues/2026-12-26/shot-{j}.jpg',duration_s=195,chapters=[dict(id=str(i),start=(i%10)*18) for i in range(j*10,j*10+10)],footage_story_ids=[str(i) for i in range(j*10,j*10+5)]) for j in range(3)]
 return dict(issue='2026-12-26',stories=stories,videos=videos,clips=[],video_selection={'ranked_ids':[str(i) for i in range(50)]})


def test_three_real_roundups_per_network_and_idempotent_replanning(desk):
 p=paper();store.add_post(desk,NOW,'https://bought.media',p['issue'],'discord','issue','','old draft','https://bought.media',{}, {},NOW)
 assert compose.plan(desk,p,'https://bought.media',NOW,NOW)==36
 posts=desk.execute("SELECT * FROM social_posts WHERE kind='roundup'").fetchall()
 for platform in store.PLATFORMS:
  rows=[r for r in posts if r['platform']==platform];assert len(rows)==3
  assert all(json.loads(r['media'])['video'].startswith('https://bought.media/issues/') for r in rows)
  assert all('1080p' in json.loads(r['media'])['video'] for r in rows)
  if platform == 'instagram':
   assert all('bought.media' in r['text'] and 'link in bio' not in r['text'] for r in rows)
  assert [r['target'] for r in rows]==[f'https://bought.media/#brief-2026-12-26-{i}' for i in range(1,4)]
 assert compose.plan(desk,p,'https://bought.media',NOW,NOW)==0
 assert desk.execute("SELECT status FROM social_posts WHERE kind='issue'").fetchone()[0]=='skipped'


def test_instagram_captions_identify_the_issue_and_its_own_chapters(desk):
    p = paper()
    compose.plan(desk, p, 'https://bought.media', NOW, NOW)
    rows = desk.execute("SELECT text FROM social_posts WHERE platform='instagram' ORDER BY scheduled_at").fetchall()
    assert len(rows) == 3
    for i, row in enumerate(rows):
        caption = row['text']
        assert f"Topic {i} · 26 December 2026 · 10 stories" in caption
        assert f"Company {i*10} news" in caption and f"Company {i*10+1} news" in caption
        assert f"Company {i*10+2} news" not in caption
        assert "Read the full newspaper at bought.media" in caption and len(caption) <= compose.LIMITS['instagram']
    assert "26 December 2026" not in desk.execute("SELECT text FROM social_posts WHERE platform='facebook'").fetchone()[0]
    p['issue'] = '2026-12-27'
    p['stories'][0]['t'] = '@other {link}'
    p['stories'][1]['t'] = 'See https://example.invalid'
    changed = compose.instagram_caption(p, p['videos'][0])
    assert '27 December 2026' in changed and '@other' not in changed and '{link}' not in changed and 'https://' not in changed


def test_private_and_incomplete_papers_cannot_be_social_roundups(desk):
 p=paper();p['review_only']=True
 with pytest.raises(ValueError,match='Private'):compose.plan(desk,p,'https://bought.media',NOW,NOW)
 p=paper();p['stories']=p['stories'][:49]
 with pytest.raises(ValueError,match='50 distinct'):compose.plan(desk,p,'https://bought.media',NOW,NOW)
 assert desk.execute('SELECT COUNT(*) FROM social_posts').fetchone()[0]==0


def test_paid_x_is_waiting_and_already_sent_rows_cannot_be_sent_twice(desk):
 p=paper();compose.plan(desk,p,'https://bought.media',NOW,NOW)
 row=desk.execute("SELECT * FROM social_posts WHERE platform='x'").fetchone()
 class X(platforms.X):
  def configured(self):return True
  def post(self,post):raise AssertionError('Paid post must not run')
 assert run.post_one(desk,row,NOW,{'x':X()})=='waiting'
 row=desk.execute("SELECT * FROM social_posts WHERE platform='discord'").fetchone()
 class Net:
  manual=False
  def configured(self):return True
  def post(self,post):return {'id':'remote-1','url':'https://social.test/post/1'}
 assert run.post_one(desk,row,NOW,{'discord':Net()})=='posted'
 assert run.post_one(desk,row,NOW,{'discord':Net()})=='waiting'


def test_buffer_native_video_waits_for_confirmed_delivery(desk,monkeypatch):
 monkeypatch.setenv('CONNECT_BUFFER_API_KEY','test-only')
 monkeypatch.setenv('CONNECT_BUFFER_ORGANIZATION_ID','org')
 monkeypatch.setenv('CONNECT_BUFFER_X_CHANNEL_ID','channel-x')
 calls=[]
 def api(method,url,headers=None,body=None,raw=None,timeout=30):
  calls.append((url,body))
  if url.endswith('/uploads/url'):
   assert body['url'].endswith('1080p.mp4')
   return 200,{'id':'asset-1','status':'ready'},{}
  query=body['query']
  if 'channel(input:' in query:
   return 200,{'data':{'channel':{'id':'channel-x','organizationId':'org','name':'BoughtMediaHQ','service':'twitter','serviceId':brand.IDS['x']}}},{}
  if 'posts(first: 30' in query:return 200,{'data':{'posts':{'edges':[]}}},{}
  if 'createPost' in query:
   assert body['variables']['input']['assets']==[{'video':{'id':'asset-1'}}]
   assert body['variables']['input']['mode']=='shareNow'
   assert body['variables']['input']['metadata']=={'twitter':{'isAiGenerated':True}}
   return 200,{'data':{'createPost':{'post':{'id':'buffer-1','status':'scheduled','externalLink':None}}}},{}
  if 'post(input:' in query:
   return 200,{'data':{'post':{'id':'buffer-1','channelId':'channel-x','status':'sent','assets':[{'type':'video','id':'asset-1'}],'externalLink':'https://x.com/BoughtMediaHQ/status/1'}}},{}
  raise AssertionError(query)
 compose.plan(desk,paper(),'https://bought.media',NOW,NOW)
 row=desk.execute("SELECT * FROM social_posts WHERE platform='x' ORDER BY id LIMIT 1").fetchone()
 net=platforms.Buffer('x',request=api,desk=desk,now=NOW)
 assert run.post_one(desk,row,NOW,{'x':net})=='waiting'
 queued=desk.execute('SELECT status,external_id FROM social_posts WHERE id=?',(row['id'],)).fetchone()
 assert tuple(queued)==('submitted','buffer-1')
 assert run.reconcile_submitted(desk,NOW,{'x':net})=={'posted':1,'failed':0}
 published=desk.execute('SELECT status,url FROM social_posts WHERE id=?',(row['id'],)).fetchone()
 assert tuple(published)==('posted','https://x.com/BoughtMediaHQ/status/1')
 assert len([url for url,_ in calls if url.endswith('/uploads/url')])==1


def test_buffer_pinterest_needs_board_and_attaches_video(desk,monkeypatch):
 monkeypatch.setenv('CONNECT_BUFFER_API_KEY','test-only')
 monkeypatch.setenv('CONNECT_BUFFER_ORGANIZATION_ID','org')
 monkeypatch.setenv('CONNECT_BUFFER_PINTEREST_CHANNEL_ID','channel-pin')
 net=platforms.Buffer('pinterest',request=lambda *a,**k: (_ for _ in ()).throw(AssertionError('should not call')))
 with pytest.raises(platforms.PostError,match='board ID'):
  net.post({'text':'Bought {link}','link':'https://bought.media/go/1','media':{'video':'https://bought.media/film.mp4','title':'Bought Daily'}})


class DiscordAPI:
 def __init__(self):self.channels=[];self.messages={};self.hooks=[];self.mutations=0
 def __call__(self,method,url,headers=None,body=None):
  path=url.split('/api/v10')[1]
  if method=='GET' and path=='/users/@me':return 200,{'id':'999','bot':True},{}
  if method=='GET' and path=='/guilds/123456789012345678':return 200,{'name':'Bought readers'},{}
  if method=='GET' and path.endswith('/channels'):return 200,self.channels,{}
  if method=='POST' and path.endswith('/channels'):
   c={**body,'id':str(len(self.channels)+1)};self.channels.append(c);self.mutations+=1;return 200,c,{}
  if method=='GET' and '/messages?' in path:return 200,list(self.messages.values()),{}
  if method=='POST' and path.endswith('/messages'):
   m={**body,'id':str(len(self.messages)+100),'author':{'id':'999'}};self.messages[m['id']]=m;self.mutations+=1;return 200,m,{}
  if method=='GET' and path.endswith('/webhooks'):return 200,self.hooks,{}
  if method=='POST' and path.endswith('/webhooks'):
   h={'id':'hook','token':'private','name':body['name']};self.hooks.append(h);self.mutations+=1;return 200,h,{}
  raise AssertionError((method,path))


def test_discord_setup_reuses_channels_messages_and_webhook():
 api=DiscordAPI();client=DiscordCommunity('private-token','123456789012345678',request=api)
 result=client.setup();assert len(result['channels'])==7
 assert result['moderation']=='human moderators required'
 count=api.mutations;again=client.setup();assert api.mutations==count and again['channels']==result['channels']
 news=next(c for c in api.channels if c['name']=='daily-videos');assert news['permission_overwrites'][0]['deny']=='2048'
 discussion=next(c for c in api.channels if c['name']=='ai-and-technology');assert discussion['rate_limit_per_user']==30


def test_discord_setup_reuses_existing_rules_news_and_news_webhook():
 api=DiscordAPI()
 api.channels=[{'id':'200','name':'rules','type':0,'parent_id':None},
               {'id':'201','name':'news','type':0,'parent_id':'300'}]
 api.hooks=[{'id':'existing','token':'private','name':'Bought Media'}]
 result=DiscordCommunity('private-token','123456789012345678',request=api).setup()
 assert result['channels']['rules']=='200'
 assert result['channels']['daily-videos']=='201'
 assert result['delivery_channel_name']=='news'
 assert result['webhook']=='https://discord.com/api/webhooks/existing/private'
 assert len([c for c in api.channels if c['name']=='rules'])==1
 assert not any(c['name']=='daily-videos' for c in api.channels)


def test_discord_setup_uses_verified_existing_webhook_without_manage_permissions():
 guild='123456789012345678'; channel='201'
 webhook='https://discord.com/api/webhooks/123456789012345678/private'
 class RestrictedAPI(DiscordAPI):
  def __call__(self,method,url,headers=None,body=None):
   if method=='GET' and url==webhook:
    return 200,{'id':'123456789012345678','token':'private','guild_id':guild,'channel_id':channel},{}
   if url.endswith('/webhooks') or (method=='POST' and url.endswith('/channels')):
    raise AssertionError('Bot must not need Manage Channels or Manage Webhooks')
   return super().__call__(method,url,headers,body)
 api=RestrictedAPI()
 api.channels=[{'id':'300','name':'Bought','type':4}]
 for name,_,_ in CHANNELS:
  if name in ('rules','daily-videos'):continue
  api.channels.append({'id':str(len(api.channels)+300),'name':name,'type':0,'parent_id':'300'})
 api.channels.extend([{'id':'200','name':'rules','type':0,'parent_id':None},
                      {'id':channel,'name':'news','type':0,'parent_id':None}])
 result=DiscordCommunity('private-token',guild,request=api).setup({'webhook':webhook})
 assert result['webhook']==webhook
 assert result['channels']['daily-videos']==channel
 assert len(result['messages'])==2


def test_standalone_worker_writes_real_snapshot(desk,tmp_path,monkeypatch):
 from pipeline import desk as dk
 monkeypatch.setattr(dk,'data_dir',lambda:tmp_path/'data')
 monkeypatch.setattr(dk,'out_dir',lambda:tmp_path/'out')
 monkeypatch.setattr(dk,'connect',lambda:desk)
 monkeypatch.setattr(dk,'get_settings',lambda d:{'site_url':'https://bought.media'})
 monkeypatch.setattr(run,'tick',lambda *a:{'planned':0,'refreshed':[],'posts':{'posted':0,'failed':0,'skipped':0},'numbers':0})
 assert run.main()==0
 report=json.loads((tmp_path/'out/social-worker.json').read_text())
 assert report['result']['posts']['posted']==0 and report['posting_enabled'] is False


def test_saved_discord_and_bluesky_credentials_are_used(desk):
 from pipeline.social import accounts
 accounts.save(desk,NOW,'discord',name='Bought',access_token='https://discord.com/api/webhooks/123/private')
 accounts.save(desk,NOW,'bluesky',name='Bought',access_token='private-app-password',settings={'handle':'bought.bsky.social'})
 nets=platforms.all_platforms(desk=desk,now=NOW)
 assert nets['discord'].hook()=='https://discord.com/api/webhooks/123/private'
 assert nets['bluesky'].handle=='bought.bsky.social' and nets['bluesky'].configured()


def test_admin_renders_manual_video_drafts_without_fake_metrics(desk):
 from pipeline import social_pages
 from pipeline.social import status,learn
 compose.plan(desk,paper(),'https://bought.media',NOW,NOW)
 rows=[{'p':p,'m':None,'clicks':(0,0)} for p in store.posts(desk)]
 conns=status.rows(desk,NOW,'https://bought.media',platforms.all_platforms(desk=desk,now=NOW))
 html=social_pages.page(rows,conns,store.settings(desk),learn.analyse(desk,NOW),{})
 assert len(rows)==36 and '0 confirmed video posts on 0 channels' in html
 assert '0 scheduled' in html and '36 video posts in the queue' not in html
 # The owner took Connections, the Discord community box and the buttons on each post off the page on 1 January 2027:
 # posting runs by its timetable, and connections are changed in the code. The routes behind them still work.
 assert 'Mark as posted' not in html and 'Post now' not in html and '/admin/social/skip' not in html
 assert 'name="bot_token"' not in html and 'Discord community' not in html and '<h2>Connections</h2>' not in html
 assert html.count('<td class="tx">')==36
