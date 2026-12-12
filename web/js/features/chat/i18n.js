// features/chat/i18n.js — strings for the nearby group chat. Keys use the "chat." prefix.

import { registerMessages } from '../../core/i18n.js';

const messages = {
  'zh-TW': {
    'chat.fab': '附近聊天',
    'chat.fabUnread': '附近聊天（{n} 則未讀）',
    'chat.title': '附近聊天',
    'chat.header': '附近 {radius} · {area}',
    'chat.headerNoArea': '附近 {radius}',
    'chat.online': '{n} 人在線',
    'chat.status.connecting': '連線中…',
    'chat.status.live': '即時',
    'chat.status.offline': '離線，{s} 秒後重新連線',
    'chat.status.unauthorized': '登入已失效',

    'chat.filter.label': '篩選發言者',
    'chat.filter.all': '全部',
    'chat.filter.local': '在地人＋店家', // merchants are local recommenders too; own messages always shown
    'chat.filter.traveler': '只看旅人',

    'chat.loading': '載入附近的對話…',
    'chat.loadFailed': '無法載入聊天訊息',
    'chat.empty': '附近 {radius} 內還沒有人聊天，來打聲招呼吧！',
    'chat.emptyFiltered': '目前沒有符合篩選條件的訊息',
    'chat.distance': '距離 {dist}',
    'chat.you': '你',
    'chat.newMessages': '有新訊息 ↓',

    'chat.speakingAs': '你目前以 {role} 身分發言',
    'chat.speakingAsLoading': '判斷你的身分中…',
    'chat.loginToChat': '登入後即可加入附近聊天',
    'chat.placeholder': '跟附近的人說點什麼…',
    'chat.inputLabel': '訊息內容',
    'chat.send': '送出',
    'chat.sending': '傳送中…',
    'chat.counter': '{n}/{max}',
    'chat.tooLong': '訊息最多 {max} 字',
    'chat.sendFailed': '訊息傳送失敗，請再試一次',
    'chat.quickLabel': '快速提問',
    'chat.quick.breakfast': '有推薦的早餐嗎？',
    'chat.quick.crowd': '現在人多嗎？',
    'chat.quick.cafe': '附近有安靜的咖啡廳嗎？',
    'chat.quick.secret': '有什麼在地人才知道的地方？',
  },
  en: {
    'chat.fab': 'Nearby chat',
    'chat.fabUnread': 'Nearby chat ({n} unread)',
    'chat.title': 'Nearby chat',
    'chat.header': 'Within {radius} · {area}',
    'chat.headerNoArea': 'Within {radius}',
    'chat.online': '{n} online',
    'chat.status.connecting': 'Connecting…',
    'chat.status.live': 'Live',
    'chat.status.offline': 'Offline, retrying in {s}s',
    'chat.status.unauthorized': 'Session expired',

    'chat.filter.label': 'Filter by speaker',
    'chat.filter.all': 'All',
    'chat.filter.local': 'Locals & shops',
    'chat.filter.traveler': 'Travelers only',

    'chat.loading': 'Loading nearby conversation…',
    'chat.loadFailed': 'Could not load chat messages',
    'chat.empty': 'Nobody is chatting within {radius} yet. Say hi!',
    'chat.emptyFiltered': 'No messages match this filter',
    'chat.distance': '{dist} away',
    'chat.you': 'You',
    'chat.newMessages': 'New messages ↓',

    'chat.speakingAs': 'You are speaking as {role}',
    'chat.speakingAsLoading': 'Checking your role…',
    'chat.loginToChat': 'Sign in to join the nearby chat',
    'chat.placeholder': 'Say something to people nearby…',
    'chat.inputLabel': 'Message',
    'chat.send': 'Send',
    'chat.sending': 'Sending…',
    'chat.counter': '{n}/{max}',
    'chat.tooLong': 'Messages are limited to {max} characters',
    'chat.sendFailed': 'Could not send the message. Please try again.',
    'chat.quickLabel': 'Quick questions',
    'chat.quick.breakfast': 'Any breakfast recommendations?',
    'chat.quick.crowd': 'Is it crowded right now?',
    'chat.quick.cafe': 'Is there a quiet café nearby?',
    'chat.quick.secret': 'Any spots only locals know?',
  },
};

export function registerChatMessages() {
  registerMessages(messages);
}
