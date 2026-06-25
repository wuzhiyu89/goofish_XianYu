"""
闲鱼消息助手 - 带自动回复功能
功能：
1. 扫码登录 / 加载已保存的Cookie
2. 实时消息监听
3. 自动回复（排除自己发送的消息）
4. 关键词匹配回复
"""
import asyncio
import json
import base64
import time
from pathlib import Path

from loguru import logger
import websockets

from goofish_apis import XianyuApis, qrcode_login
from utils.goofish_utils import (
    trans_cookies, generate_device_id, generate_mid, generate_uuid, decrypt, 
    get_session_cookies_str
)
from auto_reply import AutoReplyHandler

# Cookie保存路径
COOKIE_FILE_PATH = r'.\cookie\cookie.txt'
Path(COOKIE_FILE_PATH).parent.mkdir(parents=True, exist_ok=True)

def main():
    print("\n" + "="*50)
    print("🐟 闲鱼消息助手 v2.0 - 自动回复版")
    print("功能：扫码登录 → 保存Cookie → 监听消息 → 自动回复")
    print("="*50)
    
    xianyu = None
    device_id = None
    my_user_id = None
    session_history = []
    
    # 检查是否有已保存的Cookie
    cookie_file = Path(COOKIE_FILE_PATH)
    
    if cookie_file.exists():
        print("\n📋 检测到已保存的Cookie文件")
        print("1. 使用已保存的Cookie")
        print("2. 重新扫码登录")
        
        choice = input("\n请选择 (1/2): ").strip()
        
        if choice == '1':
            # 尝试加载现有Cookie
            try:
                with open(COOKIE_FILE_PATH, 'r', encoding='utf-8') as f:
                    content = f.read().strip()
                
                cookies_list = json.loads(content)
                cookies_dict = {cookie['name']: cookie['value'] for cookie in cookies_list}
                
                print(f"\n✅ 已从文件读取Cookie: {COOKIE_FILE_PATH}")
                print(f"解析到 {len(cookies_list)} 个Cookie")
                
                device_id = generate_device_id(cookies_dict.get('unb', ''))
                my_user_id = cookies_dict.get('unb', '')
                xianyu = XianyuApis(cookies_dict, device_id)
                
            except Exception as e:
                print(f"\n⚠️  Cookie加载失败: {e}")
                choice = '2'
    
    if xianyu is None or choice == '2':
        # 重新登录
        print("\n" + "="*50)
        print("🔐 正在进行扫码登录...")
        print("="*50)
        
        try:
            xianyu = qrcode_login()
            
            # 获取Cookie字典
            cookies_dict = {}
            for c in xianyu.session.cookies:
                if c.domain and ('.goofish.com' in c.domain or '.mmstat.com' in c.domain):
                    cookies_dict[c.name] = c.value
            
            # 保存为JSON格式
            cookie_list = [{"name": k, "value": v} for k, v in cookies_dict.items()]
            with open(COOKIE_FILE_PATH, 'w', encoding='utf-8') as f:
                json.dump(cookie_list, f, indent=4, ensure_ascii=False)
            
            print(f"\n✅ Cookie已保存到: {COOKIE_FILE_PATH}")
            print(f"保存了 {len(cookie_list)} 个Cookie")
            
            device_id = generate_device_id(cookies_dict.get('unb', ''))
            my_user_id = cookies_dict.get('unb', '')
            
        except Exception as e:
            print(f"\n❌ 登录失败: {e}")
            return
    
    # 测试Cookie
    print("\n" + "="*50)
    print("🔍 正在测试Cookie...")
    print("="*50)
    
    try:
        data = xianyu.get_token()
        if 'data' in data and 'accessToken' in data['data']:
            token = data['data']['accessToken']
            print(f"\n✅ Cookie有效!")
            print(f"   Token: {token[:30]}...")
            print(f"   您的用户ID: {my_user_id}")
        else:
            print(f"\n❌ Cookie无效!")
            print(f"   错误信息: {data.get('ret', ['未知错误'])}")
            return
    except Exception as e:
        print(f"\n❌ Cookie测试失败: {e}")
        return
    
    # 显示回复规则
    print("\n" + "="*50)
    print("📋 当前自动回复规则")
    print("="*50)
    handler = AutoReplyHandler(my_user_id=my_user_id)
    print(handler.get_rules_description())
    
    # 启动消息监听
    print("\n是否启动消息监听和自动回复?")
    print("Y: 启动   N: 退出程序")
    
    choice = input("请选择 (Y/N): ").strip().upper()
    
    if choice != 'Y':
        print("\n程序退出")
        return
    
    # 启动WebSocket监听（带自动回复）
    print("\n" + "="*50)
    print("📡 启动消息监听...")
    print("="*50)
    print("\n等待新消息...")
    print("自动回复已启用，会自动回复匹配规则的消息")
    print("按 Ctrl+C 退出\n")
    
    asyncio.run(run_websocket_with_reply(xianyu, device_id, my_user_id, session_history))

async def run_websocket_with_reply(xianyu, device_id, my_user_id, session_history):
    base_url = 'wss://wss-goofish.dingtalk.com/'
    
    headers = {
        "Cookie": get_session_cookies_str(xianyu.session),
        "Host": "wss-goofish.dingtalk.com",
        "Connection": "Upgrade",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Origin": "https://www.goofish.com",
    }
    
    # 初始化自动回复处理器
    reply_handler = AutoReplyHandler(my_user_id=my_user_id)
    
    try:
        async with websockets.connect(base_url, additional_headers=headers) as websocket:
            # 初始化连接
            data = xianyu.get_token()
            token = data['data']['accessToken'] if 'data' in data and 'accessToken' in data['data'] else ''
            
            msg = {
                "lwp": "/reg",
                "headers": {
                    "cache-header": "app-key token ua wv",
                    "app-key": "444e9908a51d1cb236a27862abc769c9",
                    "token": token,
                    "ua": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36 DingTalk(2.1.5)",
                    "dt": "j",
                    "wv": "im:3,au:3,sy:6",
                    "sync": "0,0;0;0;",
                    "did": device_id,
                    "mid": generate_mid()
                }
            }
            await websocket.send(json.dumps(msg))
            
            # 同步状态
            current_time = int(time.time() * 1000)
            msg = {
                "lwp": "/r/SyncStatus/ackDiff",
                "headers": {"mid": generate_mid()},
                "body": [{
                    "pipeline": "sync",
                    "tooLong2Tag": "PNM,1",
                    "channel": "sync",
                    "topic": "sync",
                    "highPts": 0,
                    "pts": current_time * 1000,
                    "seq": 0,
                    "timestamp": current_time
                }]
            }
            await websocket.send(json.dumps(msg))
            
            print("✅ WebSocket连接成功!\n")
            
            # 监听消息
            async for message in websocket:
                try:
                    message = json.loads(message)
                    
                    # 发送ACK
                    ack = {
                        "code": 200,
                        "headers": {
                            "mid": message["headers"].get("mid", generate_mid()),
                            "sid": message["headers"].get("sid", ''),
                        }
                    }
                    if 'app-key' in message["headers"]:
                        ack["headers"]["app-key"] = message["headers"]["app-key"]
                    await websocket.send(json.dumps(ack))
                    
                    # 解析消息
                    try:
                        data = message["body"]["syncPushPackage"]["data"][0]["data"]
                        data = json.loads(data)
                    except:
                        try:
                            data = decrypt(message["body"]["syncPushPackage"]["data"][0]["data"])
                            msg_data = json.loads(data)
                            
                            send_user_name = msg_data["1"]["10"]["reminderTitle"]
                            send_user_id = msg_data["1"]["10"]["senderUserId"]
                            send_message = msg_data["1"]["10"]["reminderContent"]
                            cid = msg_data["1"]["2"].split('@')[0]
                            
                            # 检查是否是自己发送的消息
                            if reply_handler.is_my_message(send_user_id):
                                print(f"⏭️  跳过自己发送的消息 (CID: {cid})")
                                continue
                            
                            # 保存到历史
                            session_info = {
                                "cid": cid,
                                "user_id": send_user_id,
                                "user_name": send_user_name,
                                "last_message": send_message,
                                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
                            }
                            
                            # 检查是否已存在
                            existing = False
                            for i, s in enumerate(session_history):
                                if s["cid"] == cid:
                                    session_history[i] = session_info
                                    existing = True
                                    break
                            if not existing:
                                session_history.append(session_info)
                            
                            # 显示消息
                            print("\n" + "="*60)
                            print("📩 收到新消息!")
                            print("="*60)
                            print(f"👤 发送者: {send_user_name}")
                            print(f"🆔 用户ID: {send_user_id}")
                            print(f"💬 会话ID (CID): {cid}")
                            print(f"📝 消息内容: {send_message}")
                            print("="*60)
                            
                            # 自动回复
                            reply = reply_handler.get_reply(send_message, send_user_id)
                            if reply:
                                print(f"\n🤖 自动回复: {reply}")
                                await send_text_message(websocket, cid, send_user_id, reply)
                                print("✅ 回复已发送")
                            else:
                                print(f"\nℹ️  无匹配规则，不自动回复")
                            
                            print(f"\n📊 当前已监听到 {len(session_history)} 个会话:")
                            for i, s in enumerate(session_history, 1):
                                print(f"   {i}. [{s['user_name']}] CID={s['cid']}")
                            print()
                            
                        except Exception as e:
                            pass
                            
                except Exception as e:
                    pass
                    
    except KeyboardInterrupt:
        print("\n\n正在退出...")
        if session_history:
            print("\n📋 监听期间收集到的会话列表:")
            for i, s in enumerate(session_history, 1):
                print(f"\n   会话 {i}:")
                print(f"   - 用户名: {s['user_name']}")
                print(f"   - 用户ID: {s['user_id']}")
                print(f"   - CID: {s['cid']}")
                print(f"   - 最后消息: {s['last_message']}")
    except Exception as e:
        print(f"\n❌ WebSocket连接失败: {e}")

async def send_text_message(websocket, cid, toid, text):
    """
    发送文本消息
    :param websocket: WebSocket连接对象
    :param cid: 会话ID
    :param toid: 接收者ID
    :param text: 消息内容
    """
    payload = {
        "contentType": 1,
        "text": {
            "text": text
        }
    }
    text_base64 = str(base64.b64encode(json.dumps(payload).encode('utf-8')), 'utf-8')
    
    msg = {
        "lwp": "/r/MessageSend/sendByReceiverScope",
        "headers": {
            "mid": generate_mid()
        },
        "body": [
            {
                "uuid": generate_uuid(),
                "cid": f"{cid}@goofish",
                "conversationType": 1,
                "content": {
                    "contentType": 101,
                    "custom": {
                        "type": 1,
                        "data": text_base64
                    }
                },
                "redPointPolicy": 0,
                "extension": {
                    "extJson": "{}"
                },
                "ctx": {
                    "appVersion": "1.0",
                    "platform": "web"
                },
                "mtags": {},
                "msgReadStatusSetting": 1
            },
            {
                "actualReceivers": [
                    f"{toid}@goofish"
                ]
            }
        ]
    }
    
    await websocket.send(json.dumps(msg))

if __name__ == '__main__':
    main()