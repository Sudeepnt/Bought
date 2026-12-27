"""Idempotent setup of Bought channels in an owner-authorized Discord server.

This provisions channels and real bot-authored welcome/rules messages. It does
not create fake activity or claim that an unconnected server is being moderated.
"""
import re
from .social.platforms import http, PostError

CHANNELS = (
    ('welcome', 'Start here: Bought, three daily video briefings and source-backed news.', True),
    ('rules', 'Be civil, cite sources, avoid spam and protect personal information.', True),
    ('daily-videos', 'The three daily Bought video briefings.', True),
    ('ai-and-technology', 'Discuss AI, technology and product launches.', False),
    ('business-and-founders', 'Discuss companies, founders and the technology economy.', False),
    ('geopolitics', 'Discuss geopolitics with links to original reporting.', False),
    ('feedback', 'Corrections, questions and suggestions for Bought.', False),
)


class DiscordCommunity:
    def __init__(self, token, guild, request=http):
        if not token or not re.fullmatch(r'\d{16,22}', guild or ''):
            raise ValueError('A Discord bot token and server ID are required')
        self.token, self.guild, self.request = token, guild, request

    def call(self, method, path, body=None):
        try:
            status, data, _ = self.request(method, 'https://discord.com/api/v10'+path,
                headers={'Authorization':'Bot '+self.token}, body=body)
        except PostError:raise ValueError('Could not reach Discord; retry the setup later') from None
        # Never expose the token or webhook URLs in errors or responses.
        if status >= 300:
            raise ValueError(f'Discord server operation failed (HTTP {status}); check bot access and Manage Channels / Manage Webhooks permissions')
        return data

    def setup(self, previous=None):
        previous = previous or {}
        me = self.call('GET', '/users/@me')
        if not me.get('bot'):
            raise ValueError('Use a Discord bot account, not a personal user token')
        guild = self.call('GET', '/guilds/'+self.guild)
        channels = self.call('GET', '/guilds/'+self.guild+'/channels')
        category = next((c for c in channels if c.get('name')=='Bought' and c['type']==4), None)
        if category is None:
            category = self.call('POST', '/guilds/'+self.guild+'/channels', {'name':'Bought','type':4})
        ids = {}
        for name, topic, readonly in CHANNELS:
            channel = next((c for c in channels if c.get('name')==name and c.get('parent_id')==category['id'] and c['type']==0),None)
            # The live server already has its Community rules channel and a
            # #news webhook. Reuse them instead of making confusing duplicates.
            if channel is None and name in ('rules', 'daily-videos'):
                existing_name = 'rules' if name == 'rules' else 'news'
                channel = next((c for c in channels if c.get('name')==existing_name and c['type']==0),None)
            if channel is None:
                body = dict(name=name,type=0,parent_id=category['id'],topic=topic,rate_limit_per_user=0 if readonly else 30)
                if readonly:
                    body['permission_overwrites']=[dict(id=self.guild,type=0,allow='1024',deny='2048'),dict(id=me['id'],type=1,allow='68608',deny='0')]
                channel = self.call('POST','/guilds/'+self.guild+'/channels',body)
            ids[name] = channel['id']
        messages = dict(previous.get('messages', {}))
        texts = {'welcome': 'Welcome to Bought. Watch three daily briefings, read 50 source-backed stories at https://bought.media/, and discuss the reporting here. This welcome is posted by the Bought bot.',
                 'rules': 'Be civil. Link to sources and distinguish facts from claims. No spam, scams, harassment or sharing private information. Use #feedback for corrections; contact a server moderator for member issues.'}
        for name, text in texts.items():
            if name not in messages:
                existing=self.call('GET','/channels/'+ids[name]+'/messages?limit=20')
                message=next((m for m in existing if m.get('content')==text and m.get('author',{}).get('id')==me['id']),None)
                if message is None:message=self.call('POST','/channels/'+ids[name]+'/messages',{'content':text,'allowed_mentions':{'parse':[]}})
                messages[name]=message['id']
        # The owner may have created the channels in Discord and supplied an
        # existing #news webhook. Verify that hook against Discord directly so
        # routine setup does not require Manage Webhooks on the publisher bot.
        hook = None
        verified_hook = None
        existing_hook = previous.get('webhook', '')
        if re.fullmatch(r'https://discord\.com/api/webhooks/\d{16,22}/[^/?#]+', existing_hook):
            try:
                status, data, _ = self.request('GET', existing_hook)
            except PostError:
                status, data = 0, {}
            if status == 200 and data.get('guild_id') == self.guild and data.get('channel_id') == ids['daily-videos']:
                hook = data
                verified_hook = existing_hook
        if hook is None:
            hooks=self.call('GET','/channels/'+ids['daily-videos']+'/webhooks')
            hook=next((h for h in hooks if h.get('name') in ('Bought daily videos','Bought Media') and h.get('token')),None)
            if hook is None:hook=self.call('POST','/channels/'+ids['daily-videos']+'/webhooks',{'name':'Bought daily videos'})
        return dict(guild_id=self.guild,guild_name=guild['name'],channels=ids,messages=messages,
                    delivery_channel_name=next((c['name'] for c in channels if c['id']==ids['daily-videos']), 'daily-videos'),
                    webhook=verified_hook or 'https://discord.com/api/webhooks/'+hook['id']+'/'+hook['token'],moderation='human moderators required')
