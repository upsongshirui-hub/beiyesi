"""仅供本机开发联调：模拟身份、教材和作答，不是生产后端。"""
import argparse, hashlib, json, math, re, secrets, threading, time
from datetime import datetime, timezone
from copy import deepcopy
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from moni_geren import CATALOG, SHOWCASE, DEFAULT_PREFERENCES, AVATARS
from moni_neirong import COURSES, CLASSES, SECTIONS, QUESTIONS, THINKING, lesson

HERE = Path(__file__).resolve().parent
STATE = HERE / "yunxing_zhuangtai.json"
DATA = {"users": {}, "work": {}, "topics": {}}
SESSIONS, CODES, LOCK = {}, {}, threading.RLock()
def now(): return datetime.now(timezone.utc).isoformat()
def valid_password(value):
    return isinstance(value,str) and 8<=len(value)<=128 and bool(re.search(r"[A-Za-z]",value)) and bool(re.search(r"[0-9]",value))
def persist():
    temp = STATE.with_suffix(".tmp")
    temp.write_text(json.dumps(DATA, ensure_ascii=False), encoding="utf-8")
    temp.replace(STATE)
def work(u,c,s):
    key=f"{u['id']}|{c['id']}|{c['revision']}|{s}"
    return DATA["work"].setdefault(key,dict(completed=[],resume="daoru-wen",snapshots=[],records=[],updated=now(),attempt=dict(id=secrets.token_hex(8),revision=0,submitted=False,answers={},thoughts={},marked=[])))
def result(w):
    a=w["attempt"]
    rows=[dict(q,selected=a["answers"].get(q["id"],[]),isCorrect=set(a["answers"].get(q["id"],[]))==set(q["correct"])) for q in QUESTIONS]
    count=sum(q["isCorrect"] for q in rows)
    return dict(correct=count,total=len(rows),accuracy=round(count/len(rows)*100),questions=rows,thinking=[dict(t,response=a["thoughts"].get(t["id"],"")) for t in THINKING],submittedAt=a["submittedAt"])
def progress(w):
    return dict(completed=w["completed"],total=len(SECTIONS)+2,done=len(w["completed"])+int(w["attempt"]["submitted"])+int(bool(w["snapshots"])),contentTotal=len(SECTIONS),labDone=int(bool(w["snapshots"])),labTotal=1,submitted=w["attempt"]["submitted"],accuracy=result(w)["accuracy"] if w["attempt"]["submitted"] else None,resume=w["resume"],updated=w["updated"])
def record(w,c,s,kind,text):
    w["updated"]=now()
    w["records"].insert(0,dict(id=secrets.token_hex(6),courseId=c["id"],courseTitle=c["title"],scene=s,kind=kind,text=text,createdAt=now()))
def visible(c,u):
    scenes=["gongkai"]+["banji:"+b["id"] for b in CLASSES if b["id"] in u["classes"] and c["id"] in b["courses"]]
    labels={"gongkai":"公开课程", **{"banji:"+b["id"]:b["name"] for b in CLASSES if "banji:"+b["id"] in scenes}}
    return dict(c,scenes=scenes,sceneLabels=labels)
class Failure(Exception):
    def __init__(self,status,message): self.status,self.message=status,message
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,body,status=200,cookie=None):
        raw=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(raw)))
        if cookie: self.send_header("Set-Cookie",cookie)
        self.end_headers(); self.wfile.write(raw)
    def user(self,required=True):
        cookies=SimpleCookie(self.headers.get("Cookie",""))
        token=cookies.get("jinke_yanshi_session")
        u=DATA["users"].get(SESSIONS.get(token.value if token else ""))
        if required and not u: raise Failure(401,"登录状态已失效，请重新登录。")
        return u
    def public(self,u): return dict({k:u[k] for k in ("id","name","role","email")},avatar=u.get("avatar","ye"),**({"phone":u["phone"]} if u.get("phone") else {}))
    def authenticate(self,u):
        token=secrets.token_urlsafe(24); SESSIONS[token]=u["id"]
        self.send(self.public(u),cookie=f"jinke_yanshi_session={token}; HttpOnly; SameSite=Lax; Path=/")
    def do_GET(self): self.handle_api("GET")
    def do_POST(self): self.handle_api("POST")
    def do_PUT(self): self.handle_api("PUT")
    def handle_api(self,method):
        try:
            with LOCK:
                self.route(method)
                if method!="GET": persist()
        except Failure as e: self.send(dict(message=e.message),e.status)
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception as e:
            print(type(e).__name__,str(e),flush=True)
            self.send(dict(message="开发服务处理失败，请重试。"),500)
    def route(self,method):
        url=urlparse(self.path); path=url.path.removeprefix("/api"); query=parse_qs(url.query); body={}
        if method!="GET":
            origin=self.headers.get("Origin")
            if origin and urlparse(origin).netloc!=self.headers.get("Host"): raise Failure(403,"不允许跨站写入。")
            length=int(self.headers.get("Content-Length",0))
            if length>400000: raise Failure(413,"本次内容过长。")
            try: body=json.loads(self.rfile.read(length) or "{}")
            except ValueError: raise Failure(400,"请求格式不正确。")
            if not isinstance(body,dict): raise Failure(400,"请求需要对象。")
        if path=="/environment": return self.send(dict(demo=True,browserNarration=True,codeExecution=False,registration=True))
        if path=="/session":
            u=self.user(False); return self.send(self.public(u) if u else None)
        if path.startswith("/auth/") and method=="POST": return self.auth(path.split("/")[-1],body)
        if path=="/public/showcase" and method=="GET": return self.send(SHOWCASE)
        u=self.user()
        if path=="/catalog/disciplines" and method=="GET": return self.send(CATALOG)
        if path.startswith("/me/"): return self.personal(path,method,body,u)
        courses=[visible(c,u) for c in COURSES]
        if path=="/courses": return self.send(courses)
        if path=="/dashboard":
            return self.send(dict(courses=courses,progress={c["id"]+"|"+s:progress(work(u,c,s)) for c in courses for s in c["scenes"]},classes=[b for b in CLASSES if b["id"] in u["classes"]],recent=sorted([r for k,w in DATA["work"].items() if k.startswith(u["id"]+"|") for r in w["records"]],key=lambda r:r["createdAt"],reverse=True)[:20]))
        if path=="/classes":
            if method=="POST":
                cid={"JX2401":"jike2401","SJ2402":"shuju2402"}.get(str(body.get("code","")).strip().upper())
                if not cid: raise Failure(422,"没有找到此班级码，请核对后再试。")
                if cid not in u["classes"]: u["classes"].append(cid)
            return self.send([b for b in CLASSES if b["id"] in u["classes"]])
        if path=="/records":
            return self.send(sorted([r for k,w in DATA["work"].items() if k.startswith(u["id"]+"|") for r in w["records"]],key=lambda r:r["createdAt"],reverse=True))
        if path=="/media/huigui.webm": return self.video()
        match=re.fullmatch(r"/courses/([^/]+)(?:/(.*))?",path)
        if not match: raise Failure(404,"页面或接口不存在。")
        cid,action=match.groups(); c=next((c for c in courses if c["id"]==cid),None)
        if not c: raise Failure(404,"课程不存在或已撤回。")
        scene=query.get("scene",["gongkai"])[0]
        if scene not in c["scenes"]: raise Failure(403,"你没有此班级课程的访问权限。")
        if body.get("version",c["revision"])!=c["revision"]: raise Failure(409,"课程版本已变化，请重新载入。")
        if query.get("version",[c["revision"]])[0]!=c["revision"]: raise Failure(409,"此演示服务只提供 v1.0，请返回课程概览重新进入。")
        w=work(u,c,scene); a=w["attempt"]
        if not action: return self.send(c)
        if action=="content": return self.send(lesson(c))
        if action=="progress":
            if method=="POST":
                section=body.get("completed")
                if section in [s["id"] for s in SECTIONS] and section not in w["completed"]:
                    w["completed"].append(section)
                    record(w,c,scene,"content","已完成「"+next(s["title"] for s in SECTIONS if s["id"]==section)+"」")
                if body.get("resume") in [b["id"] for s in SECTIONS for b in s["blocks"]]: w["resume"]=body["resume"]
                w["updated"]=now()
            return self.send(progress(w))
        if action=="attempt":
            if method=="PUT":
                if a["submitted"]: raise Failure(409,"本章答卷已锁定，不能修改。")
                if body.get("revision")!=a["revision"]: raise Failure(409,"草稿已在其他页面更新。请复制当前内容，再重新载入。")
                answers,thoughts=body.get("answers",{}),body.get("thoughts",{})
                if not isinstance(answers,dict) or not isinstance(thoughts,dict): raise Failure(422,"作答格式不正确。")
                valid={}
                for q in QUESTIONS:
                    choices=answers.get(q["id"],[])
                    if not isinstance(choices,list) or any(v not in [o["id"] for o in q["options"]] for v in choices) or (q["type"]=="single" and len(choices)>1): raise Failure(422,"选项格式不正确。")
                    valid[q["id"]]=list(set(choices))
                if any(not isinstance(v,str) or len(v)>10000 for v in thoughts.values()): raise Failure(422,"每道思考题请控制在 10000 字以内。")
                a.update(answers=valid,thoughts={t["id"]:thoughts.get(t["id"],"") for t in THINKING},marked=[q for q in body.get("marked",[]) if q in [q["id"] for q in QUESTIONS]],revision=a["revision"]+1)
            return self.send(dict(a,questions=[{k:v for k,v in q.items() if k not in ("correct","explanation")} for q in QUESTIONS],thinking=[{k:v for k,v in t.items() if k!="reference"} for t in THINKING]))
        if action=="submit" and method=="POST":
            if a["submitted"]: return self.send(dict(submitted=True))
            if not body.get("idempotencyKey"): raise Failure(422,"缺少提交标识，请重试。")
            if body.get("revision")!=a["revision"]: raise Failure(409,"请保存当前草稿后再提交。")
            if any(not a["answers"].get(q["id"]) for q in QUESTIONS) or any(not a["thoughts"].get(t["id"],"").strip() for t in THINKING): raise Failure(422,"请完成全部选择题和思考题后再提交。")
            a.update(submitted=True,submittedAt=now(),idempotencyKey=body["idempotencyKey"])
            record(w,c,scene,"test","已提交本章 30 道选择题与 5 道思考题")
            return self.send(dict(submitted=True))
        if action=="result":
            if not a["submitted"]: raise Failure(403,"本章全部测试与思考题最终提交后，才会开放参考答案。")
            return self.send(result(w))
        if action=="snapshots":
            if method=="POST":
                snap=deepcopy(body); points=snap.get("points",[])
                if snap.get("mode")!="parameters": raise Failure(409,"Python 服务尚未接入，不能保存为已运行结果。")
                if snap.get("activityId")!=lesson(c)["experiment"]["id"]: raise Failure(422,"实验活动不匹配。")
                if not isinstance(points,list) or not 1<=len(points)<=100 or any(not isinstance(p,list) or len(p)!=2 for p in points): raise Failure(422,"数据集格式不正确。")
                values=[snap.get("w"),snap.get("b")]+[v for p in points for v in p]
                if any(not isinstance(v,(int,float)) or not math.isfinite(v) or abs(v)>1e6 for v in values): raise Failure(422,"参数需要是有限数值。")
                snap["mse"]=sum((y-snap["w"]*x-snap["b"])**2 for x,y in points)/len(points)
                snap.update(id=secrets.token_hex(8),createdAt=now()); w["snapshots"].insert(0,snap)
                record(w,c,scene,"experiment",f"保存拟合实验 · MSE {snap['mse']:.4f}")
                return self.send(snap,201)
            return self.send(w["snapshots"])
        if action=="run": raise Failure(503,"Python 执行服务尚未接入，参数实验可以正常计算。")
        if action=="material":
            if not c["download"]: raise Failure(403,"教师尚未授权本章资料下载。")
            raw=(c["subject"]+"\n"+c["title"]+"\n\n"+"\n\n".join(s["title"]+"\n"+"\n".join(b["text"] for b in s["blocks"]) for s in SECTIONS)).encode()
            self.send_response(200); self.send_header("Content-Type","text/plain; charset=utf-8"); self.send_header("Content-Disposition",'attachment; filename="benzhang_jiangyi.txt"'); self.send_header("Content-Length",str(len(raw))); self.end_headers(); return self.wfile.write(raw)
        if action=="topics" or action.startswith("topics/"):
            key=cid+"|"+c["revision"]+"|"+scene
            topics=DATA["topics"].setdefault(key,[dict(id="taolun-daodu",title="学习本章时，欢迎分享你的观察",body="改变参数前，先预测图形的变化；操作以后，再比较预测与结果。未提交测试的同学也可以参与，请不要提前公布试题答案。",author=c["teacher"],role="teacher",createdAt="2026-09-19T09:00:00+00:00",pinned=True,replies=[],point="zuixiao")])
            if method=="POST":
                content=str(body.get("body","")).strip()
                if not content or len(content)>5000: raise Failure(422,"讨论内容需要在 1—5000 字之间。")
                if action=="topics":
                    title=str(body.get("title","")).strip()
                    if not title or len(title)>100: raise Failure(422,"标题需要在 1—100 字之间。")
                    topics.append(dict(id=secrets.token_hex(6),title=title,body=content,author=u["name"],role="student",createdAt=now(),pinned=False,replies=[],point=body.get("point")))
                else:
                    topic=next((t for t in topics if t["id"]==action.split("/")[-1]),None)
                    if not topic: raise Failure(404,"讨论不存在。")
                    topic["replies"].append(dict(id=secrets.token_hex(6),author=u["name"],body=content,createdAt=now(),role="student"))
            return self.send(topics)
        raise Failure(404,"此接口未提供。")
    def auth(self,action,b):
        if action=="logout":
            token=SimpleCookie(self.headers.get("Cookie","")).get("jinke_yanshi_session")
            if token: SESSIONS.pop(token.value,None)
            return self.send(dict(ok=True),cookie="jinke_yanshi_session=; Max-Age=0; HttpOnly; SameSite=Lax; Path=/")
        if action=="demo":
            uid="tiyan-"+secrets.token_hex(6); u=dict(id=uid,name="林同学",role="student",email="demo@local.test",classes=["jike2401"])
            DATA["users"][uid]=u; w=work(u,COURSES[0],"banji:jike2401"); w.update(completed=["daoru","xianxing"],resume="zuixiao-wen"); record(w,COURSES[0],"banji:jike2401","content","已完成「认识线性关系」")
            return self.authenticate(u)
        email=str(b.get("email","")).strip().lower(); phone=str(b.get("phone","")).strip(); role=b.get("role","student")
        if bool(email)==bool(phone): raise Failure(422,"请选择一种账号方式。")
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email): raise Failure(422,"请输入有效的邮箱地址。")
        if phone:
            if not re.fullmatch(r"(?:\+86)?1[3-9]\d{9}",phone): raise Failure(422,"请输入有效的中国大陆手机号。")
            if not phone.startswith("+86"): phone="+86"+phone
        if role!="student": raise Failure(409,"教师工作台尚未接入。")
        identity=("phone:"+phone) if phone else email
        uid=hashlib.sha256((identity+"|"+role).encode()).hexdigest()[:20]
        if action=="code":
            purpose=b.get("purpose")
            if purpose not in ("register","reset"): raise Failure(422,"验证码用途不正确。")
            code=f"{secrets.randbelow(1000000):06}"; CODES[(uid,purpose)]=(code,time.time()+600)
            return self.send(dict(message="本机联调未发送短信或邮件，验证码仅供测试程序读取。",demoCode=code))
        password=b.get("password","")
        if not valid_password(password): raise Failure(422,"密码至少 8 位，必须包含字母和数字，最多 128 位。")
        hashed=hashlib.sha256(password.encode()).hexdigest()
        if action in ("register","reset"):
            expected,expiry=CODES.get((uid,action),("",0))
            if not expected or b.get("code")!=expected or expiry<time.time(): raise Failure(422,"验证码不正确或已过期。")
            if action=="register":
                if uid in DATA["users"]: raise Failure(409,"此账号已注册，请直接登录。")
                DATA["users"][uid]=dict(id=uid,name=str(b.get("name","同学")).strip()[:20] or "同学",role=role,email=email,phone=phone or None,classes=[],password=hashed)
            else:
                if uid not in DATA["users"]: raise Failure(404,"尚未找到这个学生账号。")
                DATA["users"][uid]["password"]=hashed
                for token in [t for t,v in SESSIONS.items() if v==uid]: del SESSIONS[token]
            CODES.pop((uid,action),None)
            if action=="reset": return self.send(dict(ok=True))
        elif action=="login":
            if uid not in DATA["users"] or DATA["users"][uid].get("password")!=hashed: raise Failure(422,"账号或密码不正确。")
        else: raise Failure(404,"此接口未提供。")
        return self.authenticate(DATA["users"][uid])
    def personal(self,path,method,body,u):
        if path=="/me/profile":
            if method=="PUT":
                if set(body)-{"name","avatar"}: raise Failure(422,"不能修改账号身份或其他资料字段。")
                name=body.get("name"); avatar=body.get("avatar")
                if not isinstance(name,str) or not 1<=len(name.strip())<=20 or any(ord(c)<32 for c in name): raise Failure(422,"昵称需要在 1—20 个字之间。")
                if not isinstance(avatar,str) or avatar not in AVATARS: raise Failure(422,"请选择可用头像。")
                u.update(name=name.strip(),avatar=avatar)
            elif method!="GET": raise Failure(405,"此操作不支持。")
            return self.send(self.public(u))
        if path=="/me/preferences":
            if method=="PUT":
                if set(body)!=set(DEFAULT_PREFERENCES): raise Failure(422,"设置字段不完整。")
                if type(body["narrationRate"]) not in (int,float) or body["narrationRate"] not in (.75,1,1.25,1.5) or body["textSize"] not in ("standard","comfortable","large") or type(body["reduceMotion"]) is not bool: raise Failure(422,"设置值不受支持。")
                u["preferences"]=dict(body)
            elif method!="GET": raise Failure(405,"此操作不支持。")
            return self.send(u.get("preferences",DEFAULT_PREFERENCES))
        if path=="/me/security" and method=="GET":
            return self.send(dict(passwordConfigured=bool(u.get("password")),otherSessions=max(0,sum(1 for uid in SESSIONS.values() if uid==u["id"])-1)))
        if path=="/me/password" and method=="POST":
            if not u.get("password"): raise Failure(409,"临时演示账号没有登录密码，请使用注册账号。")
            current=body.get("currentPassword"); new=body.get("newPassword")
            if set(body)!={"currentPassword","newPassword"} or not isinstance(current,str) or not valid_password(new): raise Failure(422,"新密码至少 8 位，必须包含字母和数字，最多 128 位。")
            if not secrets.compare_digest(hashlib.sha256(current.encode()).hexdigest(),u["password"]): raise Failure(422,"当前密码不正确。")
            if current==new: raise Failure(422,"新密码不能与当前密码相同。")
            u["password"]=hashlib.sha256(new.encode()).hexdigest()
            for token in [t for t,uid in SESSIONS.items() if uid==u["id"]]: del SESSIONS[token]
            return self.authenticate(u)
        if path=="/me/sessions/revoke-others" and method=="POST":
            cookie=SimpleCookie(self.headers.get("Cookie","")); current=cookie["jinke_yanshi_session"].value
            for token in [t for t,uid in SESSIONS.items() if uid==u["id"] and t!=current]: del SESSIONS[token]
            return self.send(dict(ok=True))
        raise Failure(404,"个人服务接口不存在。")
    def video(self):
        source=HERE/"meiti/huigui.webm"
        if not source.is_file(): raise Failure(404,"预制视频暂不可用。")
        size=source.stat().st_size; start,end,status=0,size-1,200; interval=self.headers.get("Range")
        if interval:
            match=re.fullmatch(r"bytes=(\d+)-(\d*)",interval)
            if not match: raise Failure(416,"视频范围不正确。")
            first,last=match.groups(); start,end,status=int(first),min(int(last) if last else size-1,size-1),206
            if start>end: raise Failure(416,"视频范围超出文件。")
        self.send_response(status); self.send_header("Content-Type","video/webm"); self.send_header("Accept-Ranges","bytes"); self.send_header("Cache-Control","private, no-store")
        if status==206: self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length",str(end-start+1)); self.end_headers()
        with source.open("rb") as file: file.seek(start); self.wfile.write(file.read(end-start+1))

if __name__=="__main__":
    parser=argparse.ArgumentParser(); parser.add_argument("--port",type=int,default=8788); parser.add_argument("--state",type=Path,default=STATE); args=parser.parse_args(); STATE=args.state
    if STATE.is_file(): DATA=json.loads(STATE.read_text(encoding="utf-8"))
    print(f"津课开发服务 http://127.0.0.1:{args.port} · 模拟身份与教材",flush=True)
    ThreadingHTTPServer(("127.0.0.1",args.port),Handler).serve_forever()
