"""
闲鱼消息助手 - 简化版
使用原始项目的 websockets 调用方式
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
    trans_cookies, generate_device_id, generate_mid, decrypt, 
    get_session_cookies_str
)

# Cookie保存路径
COOKIE_FILE_PATH = r'.\cookie\cookie.txt'
Path(COOKIE_FILE_PATH).parent.mkdir(parents=True, exist_ok=True)

def main():
    print("\n" + "="*50)
    print("🐟 闲鱼消息助手 v1.0")
    print("一站式：扫码登录 → 保存Cookie → 监听消息")
    print("="*50)
    
    xianyu = None
    device_id = None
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
        else:
            print(f"\n❌ Cookie无效!")
            print(f"   错误信息: {data.get('ret', ['未知错误'])}")
            return
    except Exception as e:
        print(f"\n❌ Cookie测试失败: {e}")
        return
    
    # 启动消息监听
    print("\n是否启动消息监听?")
    print("Y: 启动监听   N: 退出程序")
    
    choice = input("请选择 (Y/N): ").strip().upper()
    
    if choice != 'Y':
        print("\n程序退出")
        return
    
    # 启动WebSocket监听
    print("\n" + "="*50)
    print("📡 启动消息监听...")
    print("="*50)
    print("\n等待新消息...")
    print("收到消息时会显示:")
    print("  - 发送者名称")
    print("  - 发送者ID (user_id)")
    print("  - 会话ID (cid)")
    print("  - 消息内容")
    print("\n按 Ctrl+C 退出\n")
    
    # 使用原始项目的方式创建WebSocket连接
    asyncio.run(run_websocket(xianyu, device_id, session_history))

async def run_websocket(xianyu, device_id, session_history):
    base_url = 'wss://wss-goofish.dingtalk.com/'
    
    headers = {
        "Cookie": get_session_cookies_str(xianyu.session),
        "Host": "wss-goofish.dingtalk.com",
        "Connection": "Upgrade",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Origin": "https://www.goofish.com",
    }
    
    try:
        # 使用原始项目的调用方式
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
                            message = json.loads(data)
                            
                            send_user_name = message["1"]["10"]["reminderTitle"]
                            send_user_id = message["1"]["10"]["senderUserId"]
                            send_message = message["1"]["10"]["reminderContent"]
                            cid = message["1"]["2"].split('@')[0]
                            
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
        print("\n💡 可能的解决方案:")
        print("1. 尝试更新websockets库: pip install --upgrade websockets")
        print("2. 检查Python版本，建议使用Python 3.9+")

if __name__ == '__main__':
    main()
