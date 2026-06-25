"""
闲鱼消息助手 - 带自动回复功能
功能：
1. 多用户Cookie管理 / 扫码登录
2. 实时消息监听
3. 自动回复（排除自己发送的消息）
4. 关键词匹配回复
"""
import asyncio
import json
import base64
import time
import re
from pathlib import Path

from loguru import logger
import websockets

from goofish_apis import XianyuApis, qrcode_login
from utils.goofish_utils import (
    trans_cookies, generate_device_id, generate_mid, generate_uuid, decrypt, 
    get_session_cookies_str
)
from auto_reply import AutoReplyHandler

COOKIE_DIR_PATH = r'.\cookie'
Path(COOKIE_DIR_PATH).mkdir(parents=True, exist_ok=True)

def get_saved_users():
    users = []
    cookie_dir = Path(COOKIE_DIR_PATH)
    if not cookie_dir.exists():
        return users
    
    pattern = re.compile(r'^(.+)_(\d{13})\.json$')
    
    for file in cookie_dir.glob('*.json'):
        match = pattern.match(file.name)
        if match:
            username = match.group(1)
            login_time = match.group(2)
            try:
                login_datetime = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(int(login_time) / 1000))
            except:
                login_datetime = '未知时间'
            
            users.append({
                'username': username,
                'login_time': login_time,
                'login_datetime': login_datetime,
                'file_path': str(file)
            })
    
    return sorted(users, key=lambda x: x['login_time'], reverse=True)

def save_cookie(username, cookies_dict):
    timestamp = int(time.time() * 1000)
    filename = f'{username}_{timestamp}.json'
    file_path = Path(COOKIE_DIR_PATH) / filename
    
    cookie_list = [{"name": k, "value": v} for k, v in cookies_dict.items()]
    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(cookie_list, f, indent=4, ensure_ascii=False)
    
    old_files = list(Path(COOKIE_DIR_PATH).glob(f'{username}_*.json'))
    old_files.sort(reverse=True)
    
    for old_file in old_files[1:]:
        old_file.unlink()
    
    return str(file_path)

def load_cookie(file_path):
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read().strip()
    
    cookies_list = json.loads(content)
    cookies_dict = {cookie['name']: cookie['value'] for cookie in cookies_list}
    
    return cookies_dict

def get_username_from_cookies(cookies_dict):
    return cookies_dict.get('tracknick', 'unknown_user')

def is_trade_notification(msg_data):
    """检测是否为交易通知"""
    reminder_content = msg_data.get("10", {}).get("reminderContent", "")
    reminder_title = msg_data.get("10", {}).get("reminderTitle", "")
    
    trade_keywords = [
        '付款', '支付', '已买', '已付款', '支付成功', '买家已付款',
        '已下单', '拍下', '订单', '交易', '售出', '已售出',
        '退款', '收货', '确认收货', '取消订单'
    ]
    
    content = reminder_content + reminder_title
    for keyword in trade_keywords:
        if keyword in content:
            return True
    
    ext_data = msg_data.get("10", {}).get("ext", {})
    if isinstance(ext_data, dict):
        if ext_data.get("orderId") or ext_data.get("tradeStatus") or ext_data.get("tradeAction"):
            return True
    
    return False

def check_payment_status(order_id, xianyu=None):
    """查询订单支付状态"""
    if not xianyu or not order_id:
        return None
    
    try:
        order_detail = xianyu.get_order_detail(order_id)
        if order_detail and 'data' in order_detail:
            data = order_detail['data']
            return {
                'status': data.get('status', '未知'),
                'statusText': get_status_text(data.get('status', '')),
                'price': data.get('price', '未知'),
                'itemTitle': data.get('item', {}).get('title', '未知商品')
            }
    except Exception as e:
        print(f"[DEBUG] 查询订单状态失败: {e}")
    
    return None

def get_status_text(status):
    """获取订单状态文本"""
    status_map = {
        'PAID': '已付款',
        'WAIT_SELLER_SEND_GOODS': '待发货',
        'SELLER_SENT_GOODS': '已发货',
        'TRADE_CLOSED': '已关闭',
        'TRADE_SUCCESS': '交易成功',
        'WAIT_BUYER_CONFIRM_GOODS': '待收货',
    }
    return status_map.get(status, status)

def process_sync_push(sync_push_package, session_history, reply_handler=None, websocket=None, xianyu=None):
    if 'data' not in sync_push_package:
        print("[DEBUG] syncPushPackage无data字段")
        return
    
    data_list = sync_push_package['data']
    if not isinstance(data_list, list):
        print(f"[DEBUG] data不是列表: {type(data_list)}")
        return
    
    print(f"[DEBUG] syncPushPackage包含 {len(data_list)} 条数据")
    
    for item in data_list:
        try:
            object_type = item.get('objectType')
            biz_type = item.get('bizType')
            data = item.get('data')
            
            if not data or not object_type or not biz_type:
                print(f"[DEBUG] 数据不完整: objectType={object_type}, bizType={biz_type}, data={data is not None}")
                continue
            
            print(f"[DEBUG] 处理数据: objectType={object_type}, bizType={biz_type}")
            
            try:
                decoded_data = json.loads(data)
            except:
                try:
                    decoded_data = decrypt(data)
                    if isinstance(decoded_data, str):
                        decoded_data = json.loads(decoded_data)
                except Exception as e:
                    print(f"[ERROR] 解密失败: {e}")
                    continue
            
            if isinstance(decoded_data, dict):
                print(f"[DEBUG] 解密后数据: {json.dumps(decoded_data, ensure_ascii=False)[:300]}...")
                
                if "1" in decoded_data and isinstance(decoded_data["1"], dict):
                    msg_data = decoded_data["1"]
                    
                    send_user_name = msg_data.get("10", {}).get("reminderTitle", "未知")
                    send_user_id = msg_data.get("10", {}).get("senderUserId", "未知")
                    send_message = msg_data.get("10", {}).get("reminderContent", "未知")
                    cid_raw = msg_data.get("2", "")
                    cid = cid_raw.split('@')[0] if cid_raw else "未知"
                    
                    ext_data = msg_data.get("10", {}).get("ext", {})
                    if isinstance(ext_data, str):
                        try:
                            ext_data = json.loads(ext_data)
                        except:
                            ext_data = {}
                    
                    order_id = ext_data.get('orderId', '') if isinstance(ext_data, dict) else ''
                    trade_action = ext_data.get('tradeAction', '') if isinstance(ext_data, dict) else ''
                    trade_status = ext_data.get('tradeStatus', '') if isinstance(ext_data, dict) else ''
                    item_id = ext_data.get('itemId', '') if isinstance(ext_data, dict) else ''
                    
                    is_trade = is_trade_notification(msg_data)
                    
                    if send_user_name != "未知" or send_message != "未知":
                        if reply_handler and reply_handler.is_my_message(send_user_id):
                            print(f"⏭️  跳过自己发送的消息 (CID: {cid})")
                            continue
                            
                        session_info = {
                            "cid": cid,
                            "user_id": send_user_id,
                            "user_name": send_user_name,
                            "last_message": send_message,
                            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "is_trade": is_trade,
                            "order_id": order_id,
                            "trade_action": trade_action,
                            "trade_status": trade_status
                        }
                        
                        existing = False
                        for i, s in enumerate(session_history):
                            if s["cid"] == cid:
                                session_history[i] = session_info
                                existing = True
                                break
                        if not existing:
                            session_history.append(session_info)
                        
                        # 根据消息类型显示不同的标题
                        if is_trade:
                            print("\n" + "="*60)
                            print("💰 收到交易通知!")
                            print("="*60)
                        else:
                            print("\n" + "="*60)
                            print("📩 收到新消息!")
                            print("="*60)
                        
                        print(f"👤 发送者: {send_user_name}")
                        print(f"🆔 用户ID: {send_user_id}")
                        print(f"💬 会话ID (CID): {cid}")
                        print(f"📝 消息内容: {send_message}")
                        
                        # 显示交易相关信息
                        if is_trade:
                            print("-"*60)
                            print("💳 交易信息:")
                            
                            if order_id:
                                print(f"   订单号: {order_id}")
                            
                            if trade_action:
                                action_map = {
                                    'PAY': '买家付款',
                                    'BUYER_CONFIRM': '买家确认收货',
                                    'SELLER_DELAY_CONFIRM': '卖家延迟确认',
                                    'TRADE_CLOSED': '交易关闭',
                                    'MODIFY_PRICE': '修改价格',
                                    'BUY_NOW': '立即购买',
                                    'RE_PURCHASE': '再次购买'
                                }
                                print(f"   交易动作: {action_map.get(trade_action, trade_action)}")
                            
                            if trade_status:
                                print(f"   交易状态: {get_status_text(trade_status)}")
                            
                            if item_id:
                                print(f"   商品ID: {item_id}")
                            
                            # 如果是付款相关，尝试查询订单详情
                            if trade_action == 'PAY' and order_id and xianyu:
                                print("\n   🔍 正在查询订单支付状态...")
                                order_info = check_payment_status(order_id, xianyu)
                                if order_info:
                                    print(f"   ✅ 查询成功:")
                                    print(f"      订单状态: {order_info['statusText']}")
                                    print(f"      商品名称: {order_info['itemTitle']}")
                                    print(f"      订单金额: {order_info['price']}")
                                else:
                                    print(f"   ⚠️  无法查询订单详情")
                        
                        print("="*60)
                        
                        # 只对普通消息自动回复，交易通知不自动回复
                        if reply_handler and websocket and not is_trade:
                            reply = reply_handler.get_reply(send_message, send_user_id)
                            if reply:
                                print(f"\n🤖 自动回复: {reply}")
                                asyncio.create_task(send_text_message(websocket, cid, send_user_id, reply))
                                print("✅ 回复已发送")
                            else:
                                print(f"\nℹ️  无匹配规则，不自动回复")
                        
                        print(f"\n📊 当前已监听到 {len(session_history)} 个会话:")
                        trade_count = sum(1 for s in session_history if s.get('is_trade'))
                        if trade_count > 0:
                            print(f"   (其中 {trade_count} 个为交易通知)")
                        for i, s in enumerate(session_history, 1):
                            prefix = "💰" if s.get('is_trade') else "💬"
                            print(f"   {i}. {prefix} [{s['user_name']}] CID={s['cid']}")
                        print()
                    else:
                        print("[DEBUG] 消息字段不完整，跳过")
                else:
                    print("[DEBUG] 消息格式不匹配")
            else:
                print(f"[DEBUG] 解密后不是字典: {type(decoded_data)}")
                
        except Exception as e:
            print(f"[ERROR] 处理数据失败: {e}")

def main():
    print("\n" + "="*50)
    print("🐟 闲鱼消息助手 v2.1 - 自动回复版")
    print("功能：多用户Cookie管理 → 扫码登录 → 监听消息 → 自动回复")
    print("="*50)
    
    xianyu = None
    device_id = None
    my_user_id = None
    session_history = []
    
    saved_users = get_saved_users()
    
    if saved_users:
        print("\n📋 检测到已保存的用户Cookie:")
        for i, user in enumerate(saved_users, 1):
            print(f"   {i}. {user['username']} (登录时间: {user['login_datetime']})")
        print(f"   {len(saved_users) + 1}. 新用户扫码登录")
        
        while True:
            choice = input(f"\n请选择用户 (1-{len(saved_users) + 1}): ").strip()
            try:
                choice = int(choice)
                if 1 <= choice <= len(saved_users) + 1:
                    break
                else:
                    print(f"请输入 1-{len(saved_users) + 1} 之间的数字")
            except ValueError:
                print("请输入有效的数字")
        
        if choice <= len(saved_users):
            selected_user = saved_users[choice - 1]
            print(f"\n🔄 正在加载用户: {selected_user['username']}")
            
            try:
                cookies_dict = load_cookie(selected_user['file_path'])
                print(f"\n✅ 已从文件读取Cookie: {selected_user['file_path']}")
                print(f"解析到 {len(cookies_dict)} 个Cookie")
                
                device_id = generate_device_id(cookies_dict.get('unb', ''))
                my_user_id = cookies_dict.get('unb', '')
                xianyu = XianyuApis(cookies_dict, device_id)
                
            except Exception as e:
                print(f"\n⚠️  Cookie加载失败: {e}")
                choice = len(saved_users) + 1
    
    if xianyu is None or (saved_users and choice == len(saved_users) + 1) or not saved_users:
        print("\n" + "="*50)
        print("🔐 正在进行扫码登录...")
        print("="*50)
        
        try:
            xianyu = qrcode_login()
            
            cookies_dict = {}
            for c in xianyu.session.cookies:
                if c.domain and ('.goofish.com' in c.domain or '.mmstat.com' in c.domain):
                    cookies_dict[c.name] = c.value
            
            username = get_username_from_cookies(cookies_dict)
            if username == 'unknown_user':
                username = input("\n请输入该账号的用户名: ").strip() or 'unknown_user'
            
            saved_path = save_cookie(username, cookies_dict)
            
            print(f"\n✅ Cookie已保存到: {saved_path}")
            print(f"用户名: {username}")
            print(f"保存了 {len(cookies_dict)} 个Cookie")
            
            device_id = generate_device_id(cookies_dict.get('unb', ''))
            my_user_id = cookies_dict.get('unb', '')
            
        except Exception as e:
            print(f"\n❌ 登录失败: {e}")
            return
    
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
    
    print("\n" + "="*50)
    print("📋 当前自动回复规则")
    print("="*50)
    handler = AutoReplyHandler(my_user_id=my_user_id)
    print(handler.get_rules_description())
    
    print("\n是否启动消息监听和自动回复?")
    print("Y: 启动   N: 退出程序")
    
    choice = input("请选择 (Y/N): ").strip().upper()
    
    if choice != 'Y':
        print("\n程序退出")
        return
    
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
    
    reply_handler = AutoReplyHandler(my_user_id=my_user_id)
    
    try:
        async with websockets.connect(base_url, additional_headers=headers) as websocket:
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
            
            async for message in websocket:
                try:
                    message = json.loads(message)
                    print(f"\n[DEBUG] 收到消息: {json.dumps(message, ensure_ascii=False)[:500]}...")
                    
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
                    
                    if 'body' not in message:
                        print("[DEBUG] 消息无body字段，跳过")
                        continue
                    
                    body = message["body"]
                    
                    if isinstance(body, list):
                        for item in body:
                            if isinstance(item, dict) and 'syncPushPackage' in item:
                                process_sync_push(item['syncPushPackage'], session_history, reply_handler, websocket, xianyu)
                    elif isinstance(body, dict) and 'syncPushPackage' in body:
                        process_sync_push(body['syncPushPackage'], session_history, reply_handler, websocket, xianyu)
                    else:
                        print(f"[DEBUG] body格式不匹配: {type(body)}")
                            
                except Exception as e:
                    print(f"[ERROR] 消息处理失败: {e}")
                    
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
