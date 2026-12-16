// にほんご Easy Reading（まるごと12課まで）: Google スプレッドシート＋GAS のバックエンド
// 以前の Supabase 版（tools/supabase-setup.sql）と同じ10の機能を、同じ名前・同じ返り値で用意する。
//
// 設置のしかた（くわしくは tools/gas/README.md）
//   1. 新しいスプレッドシートを作り、［拡張機能］→［Apps Script］を開く
//   2. このファイルの中身を全部貼って保存し、関数「setup」を1回実行する（シートが作られる）
//   3. ［デプロイ］→［新しいデプロイ］→ 種類「ウェブアプリ」
//      次のユーザーとして実行：自分　／　アクセスできるユーザー：全員
//   4. 出てきた URL（…/exec）を easy-reading/config.js の gas: に入れる
//
// 先生がコメントを隠したいときは、comment シートの hidden 列を TRUE にする。

var SHEETS = {
  class:    ['code', 'name', 'max_members', 'created_at'],
  member:   ['uid', 'code', 'nick', 'rank', 'level', 'created_at'],
  read:     ['uid', 'story', 'chars', 'fun', 'diff', 'quit', 'secs', 'done', 'done_at', 'updated_at'],
  word:     ['uid', 'word', 'at'],
  rating:   ['dev', 'story', 'stars', 'at'],
  comment:  ['id', 'story', 'uid', 'dev', 'nick', 'body', 'hidden', 'at'],
  reaction: ['comment_id', 'dev', 'emoji', 'at'],
  heart:    ['dev', 'story', 'card', 'at'],          // フィード版：気に入った投稿（話の中の何番目か）
  view:     ['dev', 'story', 'cards', 'at'],         // フィード版：その話を最後まで見たブラウザー（cards は見た投稿の数）
  consent:  ['dev', 'ver', 'ok', 'at'],              // 研究への同意（押すたびに1行。いちばん新しい行が今の答え）
  visit:    ['session', 'dev', 'uid', 'ver', 'start', 'last', 'active_secs', 'cards', 'stories', 'exit_story', 'exit_card']  // 同意した人の訪問ごとの記録
};

var TEXT = { session: 1, ver: 1, exit_story: 1, uid: 1, code: 1, name: 1, nick: 1, level: 1, story: 1, word: 1, dev: 1, body: 1, emoji: 1 };

// 最初に1回だけ実行する。クラスの合言葉と名前はここで決める（あとからシートで直してもよい）
function setup() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  Object.keys(SHEETS).forEach(ensure);
  var cls = T('class');
  if (!cls.rows.some(function (r) { return r.code === 'nihongo'; })) cls.add({ code: 'nihongo', name: '日本語1A', max_members: 80, created_at: new Date() });
  var first = ss.getSheetByName('シート1') || ss.getSheetByName('Sheet1');
  if (first && ss.getSheets().length > 1 && first.getLastRow() === 0) ss.deleteSheet(first);
}

// シートがなければ作る（あとから足したシートも、setup をやり直さずに使えるように）
function ensure(n) {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(n) || ss.insertSheet(n);
  if (sh.getLastRow() === 0) {
    sh.appendRow(SHEETS[n]); sh.setFrozenRows(1);
    // 文字の列は「書式なしテキスト」にする（ニックネーム「123」が数字に化けないように）
    SHEETS[n].forEach(function (h, j) { if (TEXT[h]) sh.getRange(1, j + 1, sh.getMaxRows(), 1).setNumberFormat('@'); });
  }
  return sh;
}

// ---------------------------------------------------------------- 入口
function doPost(e) {
  var out;
  try {
    var b = JSON.parse(e.postData.contents || '{}');
    var f = API[b.f];
    if (!f) throw Error('unknown');
    if (WRITES[b.f]) {
      var lock = LockService.getScriptLock(); lock.waitLock(20000);
      try { out = f(b); } finally { lock.releaseLock(); }
    } else out = f(b);
  } catch (err) { out = { error: String(err.message || err) }; }
  return ContentService.createTextOutput(JSON.stringify(out === undefined ? null : out)).setMimeType(ContentService.MimeType.JSON);
}
// GET は読むだけ。…/exec?f=stats で全部の話の集計（毎週の入れかえ用）。引数なしで開くと動作確認
function doGet(e) {
  var out = (e && e.parameter && e.parameter.f === 'stats') ? API.stats({}) : { ok: true, stories: API.stats({}).length };
  return ContentService.createTextOutput(JSON.stringify(out)).setMimeType(ContentService.MimeType.JSON);
}

var WRITES = { join: 1, read: 1, word: 1, rate: 1, comment: 1, uncomment: 1, react: 1, heart: 1, view: 1, consent: 1, visit: 1 };

// ---------------------------------------------------------------- シートの読み書き
function T(name) {
  var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(name) || ensure(name);
  var v = sh.getDataRange().getValues(), head = v[0];
  var rows = v.slice(1).map(function (a, i) { var o = { _r: i + 2 }; head.forEach(function (h, j) { o[h] = TEXT[h] ? String(a[j]) : a[j]; }); return o; });
  return {
    rows: rows,
    add: function (o) { sh.appendRow(head.map(function (h) { return o[h] === undefined || o[h] === null ? '' : o[h]; })); },
    put: function (r, o) { sh.getRange(r._r, 1, 1, head.length).setValues([head.map(function (h) { var x = h in o ? o[h] : r[h]; return x === null || x === undefined ? '' : x; })]); },
    del: function (r) { sh.deleteRow(r._r); }
  };
}
function cut(s, n) { return String(s == null ? '' : s).slice(0, n); }
function tr(s) { return String(s == null ? '' : s).trim(); }
function yes(x) { return x === true || x === 'TRUE' || x === 'true'; }
function has(x) { return x !== '' && x !== null && x !== undefined; }
function round(x, d) { var m = Math.pow(10, d); return Math.round(x * m) / m; }
function avg(a) { return a.length ? a.reduce(function (s, x) { return s + Number(x); }, 0) / a.length : null; }
function ms(d) { return d instanceof Date ? d.getTime() : (d ? new Date(d).getTime() : 0); }
// 週の始まり（日本時間の月曜 0時）
function weekStart() {
  var now = new Date(), jst = new Date(now.getTime() + 9 * 3600e3);
  var dow = (jst.getUTCDay() + 6) % 7;
  var mon = Date.UTC(jst.getUTCFullYear(), jst.getUTCMonth(), jst.getUTCDate() - dow);
  return mon - 9 * 3600e3;
}
function memberOf(uid) { return T('member').rows.filter(function (m) { return m.uid === uid; })[0]; }
function groupCount(rows, key) { var o = {}; rows.forEach(function (r) { var k = r[key]; o[k] = (o[k] || 0) + 1; }); return o; }

// ---------------------------------------------------------------- 機能
var API = {
  // クラスに入る（ニックネームを決める）
  join: function (b) {
    var code = tr(b.p_code), nick = tr(b.p_nick), uid = String(b.p_uid || '');
    var c = T('class').rows.filter(function (r) { return String(r.code) === code; })[0];
    if (!c) return 'code';
    if (!nick) return 'nick';
    nick = cut(nick, 12);
    var mem = T('member');
    if (mem.rows.some(function (m) { return m.code === c.code && m.nick === nick && m.uid !== uid; })) return 'taken';
    var me = mem.rows.filter(function (m) { return m.uid === uid; })[0];
    var o = { uid: uid, code: c.code, nick: nick, rank: !!b.p_rank, level: b.p_level || '' };
    if (me) mem.put(me, o);
    else {
      if (mem.rows.filter(function (m) { return m.code === c.code; }).length >= Number(c.max_members || 80)) return 'full';
      o.created_at = new Date(); mem.add(o);
    }
    var cm = T('comment');
    cm.rows.forEach(function (r) { if (r.uid === uid && r.nick !== nick) cm.put(r, { nick: nick }); });
    return 'ok';
  },

  read: function (b) {
    var uid = String(b.p_uid || '');
    if (!memberOf(uid)) return 'nouser';
    var t = T('read'), story = cut(b.p_story, 60), now = new Date();
    var r = t.rows.filter(function (x) { return x.uid === uid && x.story === story; })[0];
    var o = { uid: uid, story: story, chars: b.p_chars, fun: b.p_fun, diff: b.p_diff, quit: !!b.p_quit, updated_at: now };
    if (r) {
      o.secs = has(b.p_secs) ? b.p_secs : r.secs;
      o.done = yes(r.done) || !!b.p_done;
      o.done_at = has(r.done_at) ? r.done_at : (b.p_done ? now : '');
      t.put(r, o);
    } else {
      o.secs = b.p_secs; o.done = !!b.p_done; o.done_at = b.p_done ? now : '';
      t.add(o);
    }
    return 'ok';
  },

  word: function (b) {
    var uid = String(b.p_uid || '');
    if (!memberOf(uid)) return 'nouser';
    var t = T('word'), w = cut(b.p_word, 40);
    if (!t.rows.some(function (x) { return x.uid === uid && x.word === w; })) t.add({ uid: uid, word: w, at: new Date() });
    return 'ok';
  },

  // 広場のまとめ
  class: function (b) {
    var uid = String(b.p_uid || ''), mems = T('member').rows, me = mems.filter(function (m) { return m.uid === uid; })[0];
    if (!me) return null;
    var c = T('class').rows.filter(function (r) { return r.code === me.code; })[0] || { name: '' };
    var mine = {}; mems.forEach(function (m) { if (m.code === me.code) mine[m.uid] = m; });
    var ws = weekStart();
    var reads = T('read').rows.filter(function (r) { return mine[r.uid]; });
    var done = reads.filter(function (r) { return yes(r.done); });
    var thisWeek = done.filter(function (r) { return ms(r.done_at) >= ws; });
    var sum = function (a) { return a.reduce(function (s, r) { return s + (Number(r.chars) || 0); }, 0); };

    var byNick = {};
    thisWeek.forEach(function (r) { var m = mine[r.uid]; if (!yes(m.rank)) return; var k = m.nick; byNick[k] = byNick[k] || { nick: k, chars: 0, n: 0 }; byNick[k].chars += Number(r.chars) || 0; byNick[k].n++; });
    var rank = Object.keys(byNick).map(function (k) { return byNick[k]; }).sort(function (a, b) { return b.chars - a.chars; }).slice(0, 5);

    var funBy = {};
    reads.forEach(function (r) { if (has(r.fun)) (funBy[r.story] = funBy[r.story] || []).push(Number(r.fun)); });
    var fun = Object.keys(funBy).filter(function (k) { return funBy[k].length >= 3; })
      .map(function (k) { return { story: k, n: funBy[k].length, avg: round(avg(funBy[k]), 1) }; })
      .sort(function (a, b) { return b.avg - a.avg || b.n - a.n; }).slice(0, 5);

    var most = groupCount(done, 'story');
    most = Object.keys(most).filter(function (k) { return most[k] >= 3; }).map(function (k) { return { story: k, n: most[k] }; })
      .sort(function (a, b) { return b.n - a.n; }).slice(0, 5);

    var words = groupCount(T('word').rows.filter(function (w) { return mine[w.uid]; }), 'word');
    words = Object.keys(words).filter(function (k) { return words[k] >= 2; }).map(function (k) { return { word: k, n: words[k] }; })
      .sort(function (a, b) { return b.n - a.n; }).slice(0, 10);

    return {
      name: c.name, members: Object.keys(mine).length, total: sum(done), week: sum(thisWeek),
      mine: sum(thisWeek.filter(function (r) { return r.uid === uid; })),
      rank: rank, fun: fun, most: most, words: words
    };
  },

  // 全部の話の 平均・票数・コメント数・読了数（並べかえと毎週の入れかえに使う）
  // likes / seen はフィード版と本だな版をまとめた数：
  //   seen  = その話を見た（フィードで最後まで来た、または星を付けた）ブラウザーの数
  //   likes = そのうち、どこかの投稿にハートを付けた、または星4以上を付けたブラウザーの数
  //   hearts = ハートの合計（投稿ごとの数は heart シートにある）
  stats: function () {
    var o = {}, get = function (k) { return o[k] = o[k] || { story: k, s: [], c: 0, reads: 0, seen: {}, likes: {}, hearts: 0 }; };
    T('rating').rows.forEach(function (r) { var x = get(r.story); x.s.push(Number(r.stars)); x.seen[r.dev] = 1; if (Number(r.stars) >= 4) x.likes[r.dev] = 1; });
    T('comment').rows.forEach(function (r) { var x = get(r.story); if (!yes(r.hidden)) x.c++; });
    T('read').rows.forEach(function (r) { var x = get(r.story); if (yes(r.done)) x.reads++; });
    T('view').rows.forEach(function (r) { get(r.story).seen[r.dev] = 1; });
    T('heart').rows.forEach(function (r) { var x = get(r.story); x.hearts++; x.likes[r.dev] = 1; x.seen[r.dev] = 1; });
    return Object.keys(o).map(function (k) {
      var x = o[k];
      return { story: k, avg: x.s.length ? round(avg(x.s), 2) : null, n: x.s.length, c: x.c, reads: x.reads,
        seen: Object.keys(x.seen).length, likes: Object.keys(x.likes).length, hearts: x.hearts };
    });
  },

  // フィード版のハート（だれでも。ブラウザーごとに1投稿1つ）。p_on が false なら消す
  heart: function (b) {
    var t = T('heart'), dev = cut(b.p_dev, 64), story = cut(b.p_story, 60), card = Math.max(0, Math.min(99, Math.floor(Number(b.p_card) || 0)));
    if (!dev || !story) return 'bad';
    var r = t.rows.filter(function (x) { return x.dev === dev && x.story === story && Number(x.card) === card; })[0];
    if (b.p_on === false || b.p_on === 'false') { if (r) t.del(r); return 'off'; }
    if (!r) t.add({ dev: dev, story: story, card: card, at: new Date() });
    return 'on';
  },

  // 研究への同意・取り消し（ok は true / false）。履歴として1行ずつ足す
  consent: function (b) {
    var dev = cut(b.p_dev, 64), ver = cut(b.p_ver, 20);
    if (!dev || !ver) return 'bad';
    T('consent').add({ dev: dev, ver: ver, ok: b.p_ok === true || b.p_ok === 'true', at: new Date() });
    return 'ok';
  },

  // 訪問ごとの記録（同意した人だけ。session ごとに1行を上書きする）
  visit: function (b) {
    var dev = cut(b.p_dev, 64), ver = cut(b.p_ver, 20), ses = cut(b.p_session, 40);
    if (!dev || !ver || !ses) return 'bad';
    var last = T('consent').rows.filter(function (c) { return c.dev === dev; }).pop();
    if (!last || !yes(last.ok) || last.ver !== ver) return 'noconsent';
    var num = function (x, mx) { return Math.max(0, Math.min(mx, Math.floor(Number(x) || 0))); };
    var o = { session: ses, dev: dev, uid: cut(b.p_uid, 64), ver: ver, last: new Date(), active_secs: num(b.p_secs, 86400),
      cards: num(b.p_cards, 100000), stories: num(b.p_stories, 10000), exit_story: cut(b.p_exit_story, 60), exit_card: num(b.p_exit_card, 99) };
    var t = T('visit'), r = t.rows.filter(function (x) { return x.session === ses && x.dev === dev; })[0];
    if (r) t.put(r, o); else { o.start = new Date(); t.add(o); }
    return 'ok';
  },

  // フィード版で、その話の終わりまで来た（cards は見た投稿の数）
  view: function (b) {
    var t = T('view'), dev = cut(b.p_dev, 64), story = cut(b.p_story, 60), cards = Math.max(0, Math.min(99, Math.floor(Number(b.p_cards) || 0)));
    if (!dev || !story) return 'bad';
    var r = t.rows.filter(function (x) { return x.dev === dev && x.story === story; })[0];
    if (r) { if (cards > Number(r.cards || 0)) t.put(r, { cards: cards, at: new Date() }); }
    else t.add({ dev: dev, story: story, cards: cards, at: new Date() });
    return 'ok';
  },

  // 星（だれでも。ブラウザーごとに1話1票）
  rate: function (b) {
    var t = T('rating'), dev = cut(b.p_dev, 64), story = cut(b.p_story, 60);
    var r = t.rows.filter(function (x) { return x.dev === dev && x.story === story; })[0];
    var stars = has(b.p_stars) ? Math.max(1, Math.min(5, Math.round(Number(b.p_stars)))) : null;
    if (stars === null) { if (r) t.del(r); }
    else if (r) t.put(r, { stars: stars, at: new Date() });
    else t.add({ dev: dev, story: story, stars: stars, at: new Date() });
    var s = T('rating').rows.filter(function (x) { return x.story === story; }).map(function (x) { return x.stars; });
    return { avg: s.length ? round(avg(s), 2) : null, n: s.length };
  },

  comments: function (b) {
    var story = String(b.p_story || ''), dev = String(b.p_dev || ''), rx = T('reaction').rows;
    return T('comment').rows.filter(function (c) { return c.story === story && !yes(c.hidden); })
      .sort(function (a, b) { return ms(a.at) - ms(b.at); })
      .map(function (c) {
        var mine = rx.filter(function (x) { return Number(x.comment_id) === Number(c.id); });
        return { id: Number(c.id), nick: c.nick, body: c.body, at: new Date(ms(c.at)).toISOString(), mine: c.dev === dev,
          r: groupCount(mine, 'emoji'), my: mine.filter(function (x) { return x.dev === dev; }).map(function (x) { return x.emoji; }) };
      });
  },

  comment: function (b) {
    var uid = String(b.p_uid || ''), m = memberOf(uid);
    if (!m) return 'join';
    var body = tr(b.p_body);
    if (!body) return 'empty';
    if (body.length > 300) return 'long';
    var t = T('comment'), since = Date.now() - 10 * 60e3;
    if (t.rows.filter(function (c) { return c.uid === uid && ms(c.at) > since; }).length >= 5) return 'slow';
    var id = t.rows.reduce(function (mx, c) { return Math.max(mx, Number(c.id) || 0); }, 0) + 1;
    t.add({ id: id, story: cut(b.p_story, 60), uid: uid, dev: cut(b.p_dev, 64), nick: m.nick, body: body, hidden: false, at: new Date() });
    return 'ok';
  },

  // 自分のコメントを消す（行は残し、hidden にする）
  uncomment: function (b) {
    var t = T('comment'), r = t.rows.filter(function (c) { return Number(c.id) === Number(b.p_id) && c.dev === String(b.p_dev || ''); })[0];
    if (!r) return null;
    t.put(r, { hidden: true });
    return 'ok';
  },

  react: function (b) {
    var emoji = String(b.p_emoji || '');
    if (['like', 'funny', 'wow', 'heart'].indexOf(emoji) < 0) return 'bad';
    var t = T('reaction'), dev = cut(b.p_dev, 64), cid = Number(b.p_comment);
    if (!T('comment').rows.some(function (c) { return Number(c.id) === cid; })) return 'bad';
    var r = t.rows.filter(function (x) { return Number(x.comment_id) === cid && x.dev === dev && x.emoji === emoji; })[0];
    if (r) { t.del(r); return 'off'; }
    t.add({ comment_id: cid, dev: dev, emoji: emoji, at: new Date() });
    return 'on';
  }
};
