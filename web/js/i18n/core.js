// i18n/core.js — strings used by core modules and the app shell.
// Keys are prefixed with "core.". Features register their own in features/<x>/i18n.js.
// English ('en') is the default language; keep 'zh-TW' complete (same keys).
// "<key>_one" variants are optional singular forms (used when vars.n === 1).

export const coreMessages = {
  en: {
    'core.brand': 'Stratum',
    'core.map.label': 'Map',
    'core.mode.switchLabel': 'Switch map mode',

    'core.role.local': 'Local',
    'core.role.traveler': 'Traveler',
    'core.role.merchant': 'Merchant',

    'core.close': 'Close',
    'core.cancel': 'Cancel',
    'core.ok': 'OK',
    'core.save': 'Save',
    'core.delete': 'Delete',
    'core.retry': 'Retry',
    'core.loading': 'Loading…',
    'core.empty': 'Nothing here yet',
    'core.confirm.title': 'Confirm',

    'core.pick.default': 'Tap the map to choose a location',

    'core.error.network': 'Cannot reach the server. Please try again later.',
    'core.error.generic': 'Something went wrong: {msg}',
    'core.boot.sessionFailed': 'Sign-in failed; some features are unavailable',
    'core.boot.featureFailed': 'Failed to load "{name}"',

    'core.time.justNow': 'just now',
    'core.time.soon': 'soon',
    'core.time.minutesAgo': '{n} minutes ago',
    'core.time.minutesAgo_one': '1 minute ago',
    'core.time.hoursAgo': '{n} hours ago',
    'core.time.hoursAgo_one': '1 hour ago',
    'core.time.daysAgo': '{n} days ago',
    'core.time.daysAgo_one': '1 day ago',
    'core.time.monthsAgo': '{n} months ago',
    'core.time.monthsAgo_one': '1 month ago',
    'core.time.yearsAgo': '{n} years ago',
    'core.time.yearsAgo_one': '1 year ago',
    'core.time.minutesLater': 'in {n} minutes',
    'core.time.minutesLater_one': 'in 1 minute',
    'core.time.hoursLater': 'in {n} hours',
    'core.time.hoursLater_one': 'in 1 hour',
    'core.time.daysLater': 'in {n} days',
    'core.time.daysLater_one': 'in 1 day',
    'core.time.monthsLater': 'in {n} months',
    'core.time.monthsLater_one': 'in 1 month',
    'core.time.yearsLater': 'in {n} years',
    'core.time.yearsLater_one': 'in 1 year',

    'core.unit.m': '{n} m',
    'core.unit.km': '{n} km',

    'core.stars.label': '{n} out of 5 stars',
    'core.stars.n': '{n} stars',
    'core.stars.n_one': '1 star',
    'core.stars.input': 'Rating',
  },
  'zh-TW': {
    'core.brand': 'Stratum',
    'core.map.label': '地圖',
    'core.mode.switchLabel': '切換地圖模式',

    'core.role.local': '在地人',
    'core.role.traveler': '旅人',
    'core.role.merchant': '商家',

    'core.close': '關閉',
    'core.cancel': '取消',
    'core.ok': '確定',
    'core.save': '儲存',
    'core.delete': '刪除',
    'core.retry': '重試',
    'core.loading': '載入中…',
    'core.empty': '目前沒有資料',
    'core.confirm.title': '確認',

    'core.pick.default': '點地圖選擇位置',

    'core.error.network': '無法連線到伺服器，請稍後再試',
    'core.error.generic': '發生錯誤：{msg}',
    'core.boot.sessionFailed': '登入失敗，部分功能暫時無法使用',
    'core.boot.featureFailed': '「{name}」功能載入失敗',

    'core.time.justNow': '剛剛',
    'core.time.soon': '即將',
    'core.time.minutesAgo': '{n} 分鐘前',
    'core.time.hoursAgo': '{n} 小時前',
    'core.time.daysAgo': '{n} 天前',
    'core.time.monthsAgo': '{n} 個月前',
    'core.time.yearsAgo': '{n} 年前',
    'core.time.minutesLater': '{n} 分鐘後',
    'core.time.hoursLater': '{n} 小時後',
    'core.time.daysLater': '{n} 天後',
    'core.time.monthsLater': '{n} 個月後',
    'core.time.yearsLater': '{n} 年後',

    'core.unit.m': '{n} 公尺',
    'core.unit.km': '{n} 公里',

    'core.stars.label': '{n} / 5 顆星',
    'core.stars.n': '{n} 顆星',
    'core.stars.input': '評分',
  },
};

export default coreMessages;
