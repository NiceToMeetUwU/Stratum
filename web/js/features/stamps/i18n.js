// features/stamps/i18n.js — strings for the stamp collection. Keys are prefixed with "stamps.".
// English is the default UI language; zh-TW and ja are complete secondary translations.
// Every key must exist in all three dictionaries.

import { registerMessages } from '../../core/i18n.js';

const messages = {
  en: {
    'stamps.fab.label': 'Stamps',
    'stamps.fab.progress': '{area}: {n} of {total} stamps ({percent}%)',
    'stamps.fab.complete': '{area}: badge earned',

    'stamps.area.ookayama_jiyugaoka': 'Ookayama & Jiyugaoka',
    'stamps.area.central_tokyo': 'Central Tokyo',
    'stamps.area.funabashi': 'Funabashi',
    'stamps.area.kyoto': 'Kyoto',
    'stamps.area.onomichi': 'Onomichi',

    'stamps.card.title': '{area} stamps',
    'stamps.card.progress': '{n} of {total} stamps collected',
    'stamps.card.hint': 'Stamps hide at the spots locals and travelers love most here. Walk within 150 m of one to collect it.',
    'stamps.card.badge': 'Gold badge earned',
    'stamps.card.badgeOn': 'Every stamp found on {date}',
    'stamps.card.missing': 'Not found yet',
    'stamps.card.collectedOn': 'Collected {date}',
    'stamps.card.empty': 'This area has no stamps yet.',
    'stamps.card.all': 'All my stamps',

    'stamps.toast.collected': 'Stamp collected: {name}',
    'stamps.toast.badge': 'Gold badge! You found every stamp in {area}',

    'stamps.account.group': 'Stamps',
    'stamps.account.entry': 'My stamps',

    'stamps.overview.title': 'My stamps',
    'stamps.overview.intro': 'Collect every stamp of an area to earn its gold badge. Which spots are stamps stays a secret until you find them.',
    'stamps.overview.badges': '{n} of {total} badges',
    'stamps.overview.count': '{n}/{total}',
    'stamps.overview.loading': 'Loading your stamps…',
    'stamps.overview.failed': "Couldn't load your stamps",
    'stamps.overview.retry': 'Try again',
  },
  'zh-TW': {
    'stamps.fab.label': '集章',
    'stamps.fab.progress': '{area}：已集 {n}／{total} 枚（{percent}%）',
    'stamps.fab.complete': '{area}：已獲得徽章',

    'stamps.area.ookayama_jiyugaoka': '大岡山・自由之丘',
    'stamps.area.central_tokyo': '東京市中心',
    'stamps.area.funabashi': '船橋',
    'stamps.area.kyoto': '京都',
    'stamps.area.onomichi': '尾道',

    'stamps.card.title': '{area}集章',
    'stamps.card.progress': '已收集 {n}／{total} 枚印章',
    'stamps.card.hint': '印章藏在這一帶在地人和旅人最愛的地點。走到距離 150 公尺內就能收集。',
    'stamps.card.badge': '已獲得金徽章',
    'stamps.card.badgeOn': '{date} 集滿所有印章',
    'stamps.card.missing': '尚未找到',
    'stamps.card.collectedOn': '{date} 收集',
    'stamps.card.empty': '這個區域還沒有印章。',
    'stamps.card.all': '我的所有印章',

    'stamps.toast.collected': '收集到印章：{name}',
    'stamps.toast.badge': '金徽章！你找到了{area}的所有印章',

    'stamps.account.group': '集章',
    'stamps.account.entry': '我的印章',

    'stamps.overview.title': '我的印章',
    'stamps.overview.intro': '集滿一個區域的所有印章，就能獲得該區的金徽章。哪些地點是印章，找到之前都是秘密。',
    'stamps.overview.badges': '已獲得 {n}／{total} 枚徽章',
    'stamps.overview.count': '{n}/{total}',
    'stamps.overview.loading': '正在載入你的印章…',
    'stamps.overview.failed': '無法載入你的印章',
    'stamps.overview.retry': '再試一次',
  },
  ja: {
    'stamps.fab.label': 'スタンプ',
    'stamps.fab.progress': '{area}：{n}／{total} 個（{percent}%）',
    'stamps.fab.complete': '{area}：バッジ獲得',

    'stamps.area.ookayama_jiyugaoka': '大岡山・自由が丘',
    'stamps.area.central_tokyo': '東京都心',
    'stamps.area.funabashi': '船橋',
    'stamps.area.kyoto': '京都',
    'stamps.area.onomichi': '尾道',

    'stamps.card.title': '{area}のスタンプ',
    'stamps.card.progress': '{total} 個中 {n} 個を集めました',
    'stamps.card.hint': 'スタンプは、このあたりで地元の人にも旅行者にも愛されている場所に隠れています。150 m 以内まで近づくと集められます。',
    'stamps.card.badge': '金のバッジを獲得',
    'stamps.card.badgeOn': '{date} にすべてのスタンプを発見',
    'stamps.card.missing': 'まだ見つかっていません',
    'stamps.card.collectedOn': '{date} に獲得',
    'stamps.card.empty': 'このエリアにはまだスタンプがありません。',
    'stamps.card.all': 'すべてのスタンプ',

    'stamps.toast.collected': 'スタンプ獲得：{name}',
    'stamps.toast.badge': '金のバッジ！{area}のスタンプをすべて見つけました',

    'stamps.account.group': 'スタンプ',
    'stamps.account.entry': 'マイスタンプ',

    'stamps.overview.title': 'マイスタンプ',
    'stamps.overview.intro': 'エリアのスタンプをすべて集めると、金のバッジがもらえます。どこがスタンプかは、見つけるまで秘密です。',
    'stamps.overview.badges': 'バッジ {total} 個中 {n} 個',
    'stamps.overview.count': '{n}/{total}',
    'stamps.overview.loading': 'スタンプを読み込み中…',
    'stamps.overview.failed': 'スタンプを読み込めませんでした',
    'stamps.overview.retry': '再試行',
  },
};

export function registerStampMessages() {
  registerMessages(messages);
}
