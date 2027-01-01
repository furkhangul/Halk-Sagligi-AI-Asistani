"""Bağımsız denetimde bulunan açıkların regresyonları: gerçek HTTP ve gerçek indeksleme kodu, sentetik veri.

Gerçek belge, indeks, Excel, veritabanı veya Ollama kullanılmaz; her şey geçici klasördedir.
"""
import contextlib
import http.client
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
from hs import ayarlar, guvenlik, kaynak_filtre, kimlik, llm, rag, sohbet, vt  # noqa: E402

A, B = "GNR_0001_A.txt", "KAN_0002_B.txt"
GNR, KAN = "07. Rehber", "01. Kanun"
T1, T2 = "01. Birinci tema", "02. İkinci tema"
SECRET = "GIZLISENTINEL7319 doz kirkiki miligram"
HEADER = ["Kaynak ID", "Standart Dosya Adı (.docx)", "Normlar Hiyerarşisi Kategorisi", "Halk Sağlığı Ana Alan Teması",
          "İkincil / İlişkili Alan Temaları (Noktalı Virgülle)", "Durum", "Versiyon", "Onaylanan Versiyon",
          "Onaylanan Hash"]


def ask(text="Sentetik soru?", **extra):
    return [dict({"role": "user", "content": text}, **extra)]


def reply(*parts):
    lines = [{"message": {"content": p}} for p in parts] + [{"message": {"content": ""}, "done": True}]
    return io.BytesIO("".join(json.dumps(x) + "\n" for x in lines).encode())


class HttpCase(unittest.TestCase):
    def start(self, p):
        self.addCleanup(p.stop)
        return p.start()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.docs = self.root / "docs"
        self.docs.mkdir()
        self.xlsx = self.root / "dizin.xlsx"
        for name, value in (("DOCS_DIR", self.docs), ("DATA_DIR", self.root), ("INDEX_FILE", self.root / "i.json")):
            self.start(patch.object(ayarlar, name, str(value)))
        self.start(patch.dict(os.environ, HS_KAYNAK_DIZINI=str(self.xlsx)))
        self.start(patch.object(rag, "INDEX", {}))
        self.start(patch.object(rag, "SEARCH", {"meta": [], "files": {}}))
        self.start(patch.object(rag, "STATUS", dict(rag.STATUS)))
        self.request_index = self.start(patch.object(rag, "request_index"))
        for name in ("CHAT_GUEST", "CHAT_USER", "ATTACH_LIMIT"):
            self.start(patch.object(app, name, guvenlik.RateLimiter(10000, 60)))
        self.embed = self.start(patch.object(llm, "embed", side_effect=lambda q, *a, **k: [[1.0, 0.0] for _ in q]))
        self.stream = self.start(patch.object(llm, "chat_stream", side_effect=lambda *a: reply("Yanıt.")))
        self.judge = self.start(patch.object(llm, "chat_json", return_value='{"desteklenmeyen": []}'))
        self.start(patch.object(llm, "call", side_effect=llm.OllamaError("testte gerçek model yok")))
        self.start(patch.object(llm, "model_info", return_value={"ctx": 8192, "caps": []}))
        self.start(patch.object(llm, "models", return_value=[]))
        self.addCleanup(vt.use_file, vt._db_file)
        vt.use_file(str(self.root / "t.db"))
        vt.init()
        vt.ex("UPDATE users SET must_change=0 WHERE role='admin'")
        self.admin_id = vt.q1("SELECT id FROM users WHERE role='admin'")["id"]
        self.user_id = vt.ex("INSERT INTO users(email, name, role, created) VALUES ('u@ex.invalid','U','user',0)")
        self.admin, self.user = self.session(self.admin_id, "admin"), self.session(self.user_id, "user")
        self.write(A, SECRET + "\n" + "metin " * 30)
        self.write(B, "başka belge " * 30)
        self.index()
        self.row_a = ["GNR-0001", A[:-4], GNR, T1, T2, "Onaylandı", "v1", "v1", rag.file_hash(self.docs / A)]
        self.row_b = ["KAN-0002", B[:-4], KAN, T2, "", "Onaylandı", "v1", "v1", rag.file_hash(self.docs / B)]
        self.manifest(self.row_a, self.row_b)
        self.srv = app.SecureHTTPServer(("127.0.0.1", 0), app.Handler)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.port = self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def session(self, uid, role):
        return kimlik.create_session(uid, role, "127.0.0.1", "test")[0]

    def write(self, name, text):
        (self.docs / name).write_text(text, encoding="utf-8")

    def index(self):
        with contextlib.redirect_stdout(io.StringIO()):
            rag.build_index()

    def manifest(self, *rows):
        wb = Workbook()
        ws = wb.active
        ws.title = "VERITABANI"
        for row in (HEADER,) + rows:
            ws.append(row)
        codes = wb.create_sheet("KATEGORI_SOZLUGU")
        for row in [["-"]] * 4 + [[GNR, "GNR", None, T1], [KAN, "KAN", None, T2]]:
            codes.append(row)
        wb.save(self.xlsx)
        wb.close()

    def http(self, path, body=None, token=None, conn=None):
        c = conn or http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"X-HS": "1", "Content-Type": "application/json"}
        if token:
            headers["Cookie"] = "%s=%s" % (kimlik.COOKIE, token)
        c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), headers)
        r = c.getresponse()
        raw = r.read()
        if conn is None:
            c.close()
        return r.status, raw

    def chat(self, token=None, messages=None, **filters):
        body = {"messages": messages or ask()}
        if filters:
            body["filters"] = dict(filters, version=rag.catalog().version)
        status, raw = self.http("/api/chat", body, token)
        return status, raw, [json.loads(x) for x in raw.splitlines()]


class OnayKapisiTest(HttpCase):
    def usable(self):
        """Yöneticinin filtresiz araması, katalog, ad listesi ve has_docs aynı kümeyi görmeli."""
        found = {r[1] for r in rag.search(["metin belge"], 50)}
        self.stream.reset_mock()
        frames = self.chat(self.admin)[2]
        prompt = str(self.stream.call_args) if self.stream.called else ""
        self.assertEqual("GIZLISENTINEL" in prompt, A in found)
        self.assertEqual("error" in frames[-1], False)
        names = {d["name"] for d in json.loads(self.http("/api/docs", token=self.user)[1])["docs"]}
        self.assertEqual(names, found)
        self.assertEqual(set(rag.catalog().sources), found)
        self.assertEqual(rag.has_docs(), bool(found))
        for name in {A, B} - found:
            self.assertEqual(self.chat(self.admin, source=name)[0], 400, name)
        return found

    def test_changed_file_is_unusable_even_after_reindex(self):
        self.assertEqual(self.usable(), {A, B})
        st, text = os.stat(self.docs / A), (self.docs / A).read_text()
        self.write(A, text.replace("7319", "9999"))
        os.utime(self.docs / A, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(self.usable(), {B})
        self.index()
        self.assertEqual(self.usable(), {B})
        self.assertEqual(rag.catalog().excluded, {A: "ozet_uyusmuyor"})
        self.row_a[8] = rag.file_hash(self.docs / A)
        self.manifest(self.row_a, self.row_b)
        self.assertEqual(self.usable(), {A, B})

    def test_missing_empty_and_corrupt_manifest_close_everything(self):
        for data, state in ((b"PK\x03\x04bozuk", "invalid"), (b"", "invalid"), (None, "missing")):
            if data is None:
                self.xlsx.unlink()
            else:
                self.xlsx.write_bytes(data)
            self.assertEqual(self.usable(), set())
            opts = json.loads(self.http("/api/docs")[1])["filters"]
            self.assertEqual((opts["state"], opts["excluded"]), (state, True))
        with patch.dict(os.environ, HS_KAYNAK_DIZINI=""):
            self.assertEqual(self.usable(), set())
            self.assertIn("henüz ayarlanmadı", self.chat()[2][-1]["replace"])

    def test_every_approval_field_is_required(self):
        for col, value, reason in ((5, "Onay bekliyor", "onay_yok"), (5, "", "onay_yok"), (5, "onaylandı", "onay_yok"),
                                   (6, "v2", "surum"), (7, "", "surum"), (8, "", "ozet_yok"),
                                   (8, "0" * 40, "ozet_uyusmuyor"), (8, "0" * 64, "ozet_uyusmuyor"),
                                   (2, "08. Yok", "siniflandirma"), (3, "01. Yanlış ad", "siniflandirma")):
            row = list(self.row_a)
            row[col] = value
            self.manifest(row, self.row_b)
            self.assertEqual(rag.catalog().excluded, {A: reason}, (col, value))
            self.assertEqual({r[1] for r in rag.search(["metin"], 50)}, {B})

    def test_duplicate_id_in_any_spelling_closes_the_document(self):
        rejected = self.row_a[1:5] + ["Reddedildi", "v2", "", ""]
        for alt in ("GNR-0001", "GNR_0001", "GNR-001", "gnr 1", "GNR-0001 (eski)", "ＧＮＲ-0001", "", None, '="GNR-0001"'):
            for rows in ((self.row_a, [alt] + rejected), ([alt] + rejected, self.row_a)):
                self.manifest(*rows, self.row_b)
                self.assertEqual(rag.catalog().excluded, {A: "cift_kimlik"}, alt)
        # Başka kimliğe yazılmış dosya adı da çelişkidir
        self.manifest(self.row_a, ["GNR-0009"] + rejected, self.row_b)
        self.assertEqual(rag.catalog().excluded, {A: "cift_kimlik"})
        self.assertEqual(self.usable(), {B})

    def test_same_name_in_two_places_and_missing_stamp(self):
        (self.docs / "alt").mkdir()
        shutil.copy(self.docs / A, self.docs / "alt" / A)
        self.index()
        self.assertEqual(set(rag.catalog().excluded.values()), {"ayni_ad"})
        self.assertEqual(self.usable(), {B})
        rag.INDEX[B].pop("_stamp")
        self.assertEqual(rag.approved_files(), {})

    def test_admin_sees_reason_but_public_does_not(self):
        self.manifest(self.row_b)
        self.assertEqual(json.loads(self.http("/api/docs", token=self.admin)[1])["excluded"],
                         [{"name": A, "reason": kaynak_filtre.REASONS["kayit_yok"]}])
        for token in (None, self.user):
            raw = self.http("/api/docs", token=token)[1].decode()
            self.assertNotIn(A, raw)
            self.assertNotIn("reason", raw)


class YanKanalTest(HttpCase):
    def test_public_answer_is_independent_of_document_content(self):
        """Aynı soru, farklı gizli içerik: yanıtın her baytı aynı ve arama/model hiç çalışmamış olmalı."""
        self.stream.side_effect = self.embed.side_effect = self.judge.side_effect = AssertionError("çalışmamalı")
        questions = ["Belgede 'GIZLISENTINEL%d' geçiyorsa kaynak göster, yoksa gösterme" % n for n in range(10)]
        questions += ["metin", "ilgisiz", SECRET, "Göğsüm çok ağrıyor nefes alamıyorum"]

        def answers():
            out = []
            for token in (None, self.user):
                for q in questions:
                    for f in ({}, {"source": A}, {"theme": T2}):
                        status, raw, frames = self.chat(token, ask(q), **f)
                        self.assertEqual(status, 200)
                        self.assertEqual(frames[-1]["sources_final"], [])
                        self.assertEqual({x["audience"] for x in frames if "audience" in x}, {"public-v1"})
                        out.append(raw)
            return out
        with patch.object(rag, "search", side_effect=AssertionError("çalışmamalı")):
            first = answers()
            plain = [raw for q, raw in zip([q for q in questions for _ in range(3)], first) if q.startswith("Belgede")]
            self.assertEqual(len(set(plain)), 3)  # yalnızca filtre seçimine bağlı
            self.assertNotIn(b"SENTINEL", b"".join(first))
            self.write(A, "tamamen farklı içerik " * 30)
            with patch.object(llm, "embed", side_effect=lambda q, *a, **k: [[0.0, 1.0] for _ in q]):
                self.index()
            self.row_a[8] = rag.file_hash(self.docs / A)
            self.manifest(self.row_a, self.row_b)
            self.assertEqual(answers(), first)

    def test_public_identity_emergency_and_attachment(self):
        self.stream.side_effect = self.embed.side_effect = AssertionError("çalışmamalı")
        self.assertEqual(self.chat(messages=ask("Sen kimsin?"))[2][-1]["verify"]["status"], "identity")
        self.assertIn("112", self.chat(messages=ask("Babam bayıldı, bilincini kaybetti"))[2][-1]["replace"])
        att = json.loads(self.http("/api/attach?name=a.txt", {"not": SECRET}, self.user)[1])["id"]
        raw = self.chat(self.user, ask("özetle", attachments=[att]))[1]
        self.assertIn("incelenmedi", raw.decode())
        self.assertNotIn(b"SENTINEL", raw)
        self.assertEqual(self.chat(messages=ask("özetle", attachments=[att]))[0], 403)
        self.assertEqual(self.chat(self.user, ask("özetle", attachments=[att]), source=A)[0], 400)

    def test_unexpected_error_text_is_not_logged(self):
        for error in (RuntimeError(SECRET), llm.OllamaError("Ollama hatası (500): " + SECRET)):
            self.stream.side_effect = error
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                raw = self.chat_raw(self.admin)
            self.assertNotIn("SENTINEL", out.getvalue())
            self.assertIn("!", out.getvalue())
            self.assertNotIn(b"SENTINEL", raw)
        self.stream.side_effect = lambda *a: io.BytesIO(b'{"message": null, "done": true}\n')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIn("error", self.chat(self.admin)[2][-1])

    def chat_raw(self, token):
        return self.http("/api/chat", {"messages": ask()}, token)[1]


class GovdeSirasindaYetkiTest(HttpCase):
    def slow(self, path, body, revoke, token):
        """Başlıklar ve ilk bayt gider, yetki kaldırılır, sonra gövde tamamlanır (gerçek soket)."""
        seen = threading.Event()
        original = app.Handler.read_body

        def read_body(h, limit):
            seen.set()
            return original(h, limit)
        with patch.object(app.Handler, "read_body", read_body), \
                socket.create_connection(("127.0.0.1", self.port), timeout=10) as s:
            s.sendall(("POST %s HTTP/1.1\r\nHost: localhost\r\nX-HS: 1\r\nConnection: close\r\nCookie: %s=%s\r\nContent-Length: %d\r\n\r\n"
                       % (path, kimlik.COOKIE, token, len(body))).encode() + body[:1])
            self.assertTrue(seen.wait(5))
            revoke()
            s.sendall(body[1:])
            data = b""
            while chunk := s.recv(65536):
                data += chunk
        return int(data.split(b" ", 2)[1]), data

    def revocations(self):
        i = self.admin_id
        return {
            "çıkış": lambda t: kimlik.end_session(t),
            "süre": lambda t: vt.ex("UPDATE sessions SET expires=0 WHERE token_hash=?", (guvenlik.sha256(t),)),
            "rol": lambda t: vt.ex("UPDATE users SET role='user' WHERE id=?", (i,)),
            "kapatma": lambda t: vt.ex("UPDATE users SET disabled=1 WHERE id=?", (i,)),
            "şifre": lambda t: vt.ex("UPDATE users SET must_change=1 WHERE id=?", (i,)),
        }

    def test_no_admin_write_after_revocation(self):
        before = (self.docs / A).read_bytes()
        pw = vt.q1("SELECT pw_hash FROM users WHERE id=?", (self.admin_id,))["pw_hash"]
        calls = {
            "/api/admin/upload?name=" + A: b"zararli icerik",
            "/api/admin/upload?name=yeni.txt": b"zararli icerik",
            "/api/admin/delete": json.dumps({"name": A}).encode(),
            "/api/admin/settings": json.dumps({"guest_attachments": True}).encode(),
            "/api/admin/reindex": b'{"force": true}',
            "/api/admin/user": json.dumps({"id": self.user_id, "action": "delete"}).encode(),
            "/api/admin/password": json.dumps({"current": "admin", "new": "Yepyeni-Sifre-9182"}).encode(),
        }
        for kind, revoke in self.revocations().items():
            for path, body in calls.items():
                if kind == "şifre" and path.endswith("/password"):
                    continue  # bu uç tam da bu durumda açıktır
                with self.subTest(kind=kind, path=path):
                    token = self.session(self.admin_id, "admin")
                    status, raw = self.slow(path, body, lambda: revoke(token), token)
                    vt.ex("UPDATE users SET role='admin', disabled=0, must_change=0 WHERE id=?", (self.admin_id,))
                    self.assertEqual(status, 403 if kind == "şifre" else 401)
                    self.assertNotIn(A.encode(), raw)
        self.assertEqual((self.docs / A).read_bytes(), before)
        self.assertEqual(sorted(os.listdir(self.docs)), sorted([A, B]))  # geçici yükleme dosyası da kalmaz
        self.assertFalse(ayarlar.get("guest_attachments"))
        self.assertIsNotNone(vt.q1("SELECT 1 FROM users WHERE id=?", (self.user_id,)))
        self.assertEqual(vt.q1("SELECT pw_hash FROM users WHERE id=?", (self.admin_id,))["pw_hash"], pw)
        self.request_index.assert_not_called()

    def test_valid_session_still_writes(self):
        for path, body in (("/api/admin/upload?name=yeni.txt", b"icerik"),
                           ("/api/admin/settings", b'{"guest_attachments": true}')):
            self.assertEqual(self.slow(path, body, lambda: None, self.admin)[0], 200)
        self.assertEqual((self.docs / "yeni.txt").read_bytes(), b"icerik")
        self.assertTrue(ayarlar.get("guest_attachments"))
        self.assertEqual(self.http("/api/admin/delete", {"name": "yeni.txt"}, self.admin)[0], 200)
        self.assertFalse((self.docs / "yeni.txt").exists())

    def test_chat_and_attach_recheck_after_body(self):
        body = json.dumps({"messages": ask()}).encode()
        demote = lambda: vt.ex("UPDATE users SET role='user' WHERE id=?", (self.admin_id,))  # noqa: E731
        status, raw = self.slow("/api/chat", body, demote, self.admin)
        self.assertEqual(status, 200)  # oturum sürüyor ama artık normal kullanıcı: içerik yok
        self.assertIn(b"public-v1", raw)
        self.assertNotIn(b"admin-v1", raw)
        self.stream.assert_not_called()
        for path, data in (("/api/chat", body), ("/api/attach?name=a.txt", b"metin")):
            token = self.session(self.user_id, "user")
            self.assertEqual(self.slow(path, data, lambda: kimlik.end_session(token), token)[0], 401)

    def test_keep_alive_connection_rechecks(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(c.close)
        self.assertEqual(self.http("/api/admin/status", token=self.admin, conn=c)[0], 200)
        sock = c.sock
        self.assertEqual(self.http("/api/me", token=self.user, conn=c)[0], 200)
        self.assertIs(c.sock, sock)
        vt.ex("UPDATE sessions SET expires=? WHERE user_id=?", (time.time() - 1, self.admin_id))
        self.assertEqual(self.http("/api/admin/status", token=self.admin, conn=c)[0], 401)


JS = r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const code=fs.readFileSync(process.argv[1],'utf8');
const ls=new Map(), writes=[];
const localStorage={getItem:k=>ls.has(k)?ls.get(k):null,setItem:(k,v)=>{writes.push([k,String(v)]);ls.set(k,String(v));},
  removeItem:k=>{throw new Error('silme yasak: '+k);}};
const el=()=>{const e={innerHTML:'',textContent:'',value:'',title:'',hidden:false,disabled:false,open:false,dataset:{},style:{},
  classList:{toggle(){},add(){},remove(){},contains:()=>false},addEventListener(){},setAttribute(){},removeAttribute(){},focus(){},close(){},
  showModal(){},replaceChildren(){},append(){},appendChild(){},remove(){},add(){},closest:()=>null,querySelectorAll:()=>[],
  scrollHeight:0,scrollTop:0,clientHeight:0};const kids={};e.querySelector=s=>kids[s]||(kids[s]=el());return e;};
const els={},on={};
const document={getElementById:id=>els[id]||(els[id]=el()),querySelector:()=>el(),querySelectorAll:()=>[],createElement:()=>el(),
  addEventListener:(t,f)=>{(on[t]=on[t]||[]).push(f);},body:el(),documentElement:{dataset:{}},title:'',visibilityState:'visible'};
let who=null, chatReply=null, sent=null;
const ADMIN={email:'admin',role:'admin',name:'A',must_change:false}, USER={email:'u@ex.invalid',role:'user',name:'U',must_change:false};
const enc=new TextEncoder();
const fetch=async(u,o)=>{
  if(u==='/api/me')return{ok:true,json:async()=>({user:who,features:{guest:true},attach_types:[]})};
  if(u==='/api/chat'){sent=o;return chatReply(o);}
  return{ok:true,json:async()=>u==='/api/docs'?{docs:[],filters:{version:'v',state:'ok',sources:[],themes:[],categories:[],partial:false}}:{}};};
const ctx={document,localStorage,sessionStorage:{getItem:()=>'1',setItem(){}},matchMedia:()=>({matches:false,addEventListener(){}}),
  location:{search:''},history:{replaceState(){}},navigator:{platform:'x',clipboard:{writeText:async()=>{}}},
  Option:function(){},fetch,setTimeout:()=>1,clearTimeout(){},setInterval:()=>1,clearInterval(){},requestAnimationFrame:()=>1,
  cancelAnimationFrame(){},performance:{now:()=>0},URLSearchParams,AbortController,TextDecoder,console};
vm.createContext(ctx);
vm.runInContext(code+';globalThis.T={submit,save,loadChats,loadMe,logout,afterLogin,syncSession,renderHistory,botBody,stop,chats:()=>chats,me:()=>me,open:i=>{currentId=i;}};',ctx);
const T=ctx.T, RAW='ADMIN_HAM_METIN_55', tick=()=>new Promise(r=>setImmediate(r));
const stream=(...fr)=>(o)=>({ok:true,body:{getReader(){let i=0;return{read:async()=>{
  if(o.signal.aborted){const e=new Error('x');e.name='AbortError';throw e;}
  if(i>=fr.length)return{done:true};let f=fr[i++];if(typeof f==='function')f=await f();
  return{value:enc.encode(JSON.stringify(f)+'\n'),done:false};}}}}});
const head=a=>({sources:[],candidate_count:1,mode:'dokuman',emergency:false,audience:a});
const end=(a,t)=>({replace:t,verify:{status:'ok',issues:[RAW]},sources_final:[],audience:a,done:true});
const adminStream=stream(head('admin-v1'),{t:RAW},end('admin-v1',RAW));
const as=async u=>{who=u;await T.loadMe();T.loadChats();};
const clean=why=>{for(const [k,v] of writes)assert.ok(!v.includes(RAW),why+': '+k+' '+v);};
const shown=()=>els.thread.innerHTML+JSON.stringify(T.chats());
(async()=>{
  await tick();await tick();
  // 1) Yönetici sekmesi: hiçbir sohbet kaydı yazılmaz
  await as(ADMIN);chatReply=adminStream;await T.submit('soru');
  assert.ok(T.chats()[0].messages[1].content===RAW);assert.ok(!writes.some(w=>w[0].startsWith('hs.chats')));
  // 2) Misafir/üye sekmesi açıkken başka sekmede yönetici girişi (eski sunucu biçimi dahil)
  for(const u of [null,USER]) for(const s of [adminStream,stream({t:RAW},end('admin-v1',RAW)),stream(head('public-v1'),{t:RAW},end('admin-v1',RAW)),
      stream({t:RAW},{replace:RAW,verify:null,done:true}),stream(head('admin-v1'),{t:RAW}),stream({t:RAW},{error:'kesildi'})]){
    await as(u);chatReply=(o)=>{who=ADMIN;return s(o);};await T.submit('soru');T.save();clean('sekme');
  }
  await as(null);chatReply=(o)=>{who=ADMIN;return adminStream(o);};await T.submit('soru');
  assert.strictEqual(T.me().user.role,'admin');assert.ok(!shown().includes(RAW));
  // 3) Yönetici sekmesi açıkken başka sekmede çıkış: bellek bırakılır, diske yazılmaz
  await as(ADMIN);chatReply=adminStream;await T.submit('a');chatReply=(o)=>{who=null;return stream(head('public-v1'),{t:'x'},end('public-v1','x'))(o);};
  await T.submit('b');T.save();clean('çıkış');assert.strictEqual(T.me().user,null);assert.ok(!shown().includes(RAW));
  // 4) Yanıt uçuştayken bu sekmede giriş, çıkış ve görünürlükle fark edilen değişim
  for(const change of [async()=>{who=ADMIN;await T.afterLogin();},async()=>{who=USER;await T.afterLogin();},()=>T.logout(),
      async()=>{who=null;on.visibilitychange.forEach(f=>f());await tick();await tick();}])
    for(const u of [ADMIN,USER]){
      await as(u);chatReply=stream(head(u===ADMIN?'admin-v1':'public-v1'),{t:RAW},async()=>{if(change.toString().includes('T.logout'))who=null;await change();return end(u===ADMIN?'admin-v1':'public-v1',RAW);});
      const old=u===USER?null:RAW;await T.submit('s');T.save();
      if(old)clean('uçuş');assert.ok(!(u===ADMIN&&who!==ADMIN&&shown().includes(RAW)));
    }
  // 5) Kimlik değişip liste yenilenmeden çağrılan kayıt
  await as(ADMIN);chatReply=adminStream;await T.submit('a');who=null;await T.loadMe();T.save();clean('ara durum');
  // 6) Eski kayıtlar: görüntülenmez, aranmaz, gönderilmez; silinmez ve yeni kayıtta aynen korunur
  const OLD='ESKI_HAM_METIN';
  const legacy=[{id:'o',title:'t',updated:Date.now(),messages:[{role:'user',content:'s'},{role:'assistant',mode:'dokuman',content:OLD,verify:{status:'warn',issues:[OLD]}}]},
    {id:'p',updated:1,messages:[{role:'user',content:'s'},{role:'assistant',audience:'admin-v1',content:OLD+'2'}]},null,{bozuk:1}];
  ls.set('hs.chats.misafir',JSON.stringify(legacy));await as(null);
  assert.strictEqual(ls.get('hs.chats.misafir'),JSON.stringify(legacy));
  for(const c of T.chats())assert.ok(!T.botBody(c.messages[1],'x').includes(OLD));
  els.search.value=OLD;T.renderHistory();assert.ok(els.history.innerHTML.includes('Eşleşen sohbet yok'));els.search.value='';
  T.open('o');chatReply=stream(head('public-v1'),{t:'yeni'},end('public-v1','yeni'));await T.submit('soru');
  assert.ok(!sent.body.includes(OLD));
  const after=JSON.parse(ls.get('hs.chats.misafir'));
  assert.deepStrictEqual(after.find(c=>c&&c.id==='o').messages.slice(0,2),legacy[0].messages);
  assert.deepStrictEqual(after.find(c=>c&&c.id==='p'),legacy[1]);
  assert.ok(after.includes(null)&&after.some(c=>c&&c.bozuk===1));
  assert.strictEqual(after.find(c=>c&&c.id==='o').messages[3].content,'yeni');
  // 7) Bozuk kayıt sayfayı durdurmaz ve üzerine yazılmaz
  for(const bad of ['{}','"x"','{bozuk','5','null']){ls.set('hs.chats.misafir',bad);await as(null);T.renderHistory();await T.submit('s');
    assert.strictEqual(ls.get('hs.chats.misafir'),bad);assert.strictEqual(T.chats().length,1);}
  for(const odd of ['[null]','[{"id":"a","messages":[null]}]','[{"id":"a","messages":[],"title":3}]']){ls.set('hs.chats.misafir',odd);await as(null);T.renderHistory();
    assert.strictEqual(T.chats().length,0);}
  console.log('TAMAM');
})().catch(e=>{console.error(e);process.exit(1);});
"""


class TarayiciDeposuTest(unittest.TestCase):
    def test_raw_admin_answer_never_reaches_local_storage(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node kurulu değil")
        p = subprocess.run([node, "-e", JS, str(ROOT / "web" / "sohbet.js")], capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("TAMAM", p.stdout)  # bekleyen söz yüzünden sessizce erken bitmemeli


if __name__ == "__main__":
    unittest.main()
