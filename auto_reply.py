"""
闲鱼自动回复模块
功能：
1. 消息去重（排除自己发送的消息）
2. 关键词匹配回复（如问价格自动回答）
3. 支持多人并发消息处理
"""
import json
import re
from typing import Dict, List, Callable


class AutoReplyHandler:
    def __init__(self, my_user_id: str):
        """
        初始化自动回复处理器
        :param my_user_id: 当前用户ID（用于排除自己发送的消息）
        """
        self.my_user_id = my_user_id
        self.reply_rules = []  # 回复规则列表
        self.sent_messages = set()  # 已发送消息去重
        self.conversation_cache = {}  # 会话缓存
        
        # 注册默认回复规则
        self._register_default_rules()
    
    def _register_default_rules(self):
        """注册默认的关键词回复规则"""
        # 价格相关
        self.add_rule(
            keywords=['多少钱', '价格', '多少', '报价', '价', '米'],
            reply_func=self._reply_price,
            description='价格查询'
        )
        
        # 成色相关
        self.add_rule(
            keywords=['几成新', '成色', '新旧', '磨损'],
            reply_func=self._reply_condition,
            description='成色查询'
        )
        
        # 包邮相关
        self.add_rule(
            keywords=['包邮', '运费', '邮费', '快递'],
            reply_func=self._reply_shipping,
            description='运费查询'
        )
        
        # 能否刀
        self.add_rule(
            keywords=['刀', '便宜', '砍价', '优惠'],
            reply_func=self._reply_barter,
            description='议价请求'
        )
        
        # 联系方式
        self.add_rule(
            keywords=['微信', '电话', '联系方式', 'vx', 'qq'],
            reply_func=self._reply_contact,
            description='联系方式请求'
        )
        
        # 默认回复
        self.add_rule(
            keywords=['你好', 'hi', '哈喽', '在吗', '在'],
            reply_func=self._reply_hello,
            description='打招呼'
        )
        
        # 买家拍下商品并付款
        self.add_rule(
            keywords=['已付款', '已下单', '付款成功', '已支付', '拍下了', '下单了'],
            reply_func=self._reply_purchased,
            description='买家已付款'
        )
        
        # 买家询问购买相关
        self.add_rule(
            keywords=['拍下', '购买', '下单', '怎么买', '购买流程'],
            reply_func=self._reply_buy_guide,
            description='买家咨询购买'
        )
    def add_rule(self, keywords: List[str], reply_func: Callable, description: str = ''):
        """
        添加回复规则
        :param keywords: 关键词列表
        :param reply_func: 回复函数，接收消息内容返回回复文本
        :param description: 规则描述
        """
        self.reply_rules.append({
            'keywords': keywords,
            'reply_func': reply_func,
            'description': description
        })
    
    def is_my_message(self, sender_user_id: str) -> bool:
        """
        判断是否是自己发送的消息
        :param sender_user_id: 发送者ID
        :return: True表示是自己发送的
        """
        return sender_user_id == self.my_user_id
    
    def get_reply(self, message_content: str, sender_user_id: str = None) -> str:
        """
        根据消息内容获取回复
        :param message_content: 消息内容
        :param sender_user_id: 发送者ID（可选，用于日志）
        :return: 回复内容，无匹配返回None
        """
        # 检查是否是自己发送的消息
        if sender_user_id and self.is_my_message(sender_user_id):
            return None
        
        # 消息去重检查
        message_hash = hash(message_content + (sender_user_id or ''))
        if message_hash in self.sent_messages:
            return None
        
        # 匹配回复规则
        for rule in self.reply_rules:
            for keyword in rule['keywords']:
                if keyword in message_content:
                    reply = rule['reply_func'](message_content)
                    if reply:
                        self.sent_messages.add(message_hash)
                        return reply
        
        # 如果没有匹配规则，返回默认回复
        return self._reply_default(message_content)
    
    def clear_cache(self):
        """清除消息缓存"""
        self.sent_messages.clear()
        self.conversation_cache.clear()
    
    # ==================== 默认回复函数 ====================
    
    def _reply_price(self, message: str) -> str:
        """价格查询回复"""
        # 可以根据商品ID查询实际价格
        return "这个商品价格是【199元】，包邮哦~ 需要了解详情可以继续问我~"
    
    def _reply_condition(self, message: str) -> str:
        """成色查询回复"""
        return "商品成色很新哦，95成新，平时很爱惜使用的~"
    
    def _reply_shipping(self, message: str) -> str:
        """运费查询回复"""
        return "全国包邮的，默认发圆通快递，一般2-3天到~"
    
    def _reply_barter(self, message: str) -> str:
        """议价回复"""
        return "已经是最低价啦，不议价的哦~ 这个价格很划算了！"
    
    def _reply_contact(self, message: str) -> str:
        """联系方式回复"""
        return "平台内聊就可以啦，有什么问题直接在这里问我~"
    
    def _reply_hello(self, message: str) -> str:
        """打招呼回复"""
        return "你好呀~ 请问有什么可以帮到你的？"
    
    def _reply_purchased(self, message: str) -> str:
        """买家已付款回复"""
        return "谢谢您，已成功拍下，发货yyds！"
    
    def _reply_buy_guide(self, message: str) -> str:
        """买家咨询购买流程回复"""
        return "直接点击商品页面的【我想要】按钮，然后按照提示下单付款就可以啦~ 付款后我会尽快发货！"
    
    def _reply_default(self, message: str) -> str:
        """默认回复"""
        return None  # 不回复未知消息
        
    def get_rules_description(self) -> str:
        """获取所有规则描述"""
        lines = ["当前回复规则："]
        for i, rule in enumerate(self.reply_rules, 1):
            lines.append(f"  {i}. {rule['description']}: {'、'.join(rule['keywords'])}")
        return '\n'.join(lines)


# ==================== 使用示例 ====================
if __name__ == '__main__':
    # 示例：模拟自动回复
    handler = AutoReplyHandler(my_user_id='my_user_id_123')
    
    print(handler.get_rules_description())
    print("\n" + "="*50)
    
    # 测试消息
    test_messages = [
        {"sender_id": "other_user_001", "content": "你好，这个多少钱？"},
        {"sender_id": "other_user_002", "content": "包邮吗？"},
        {"sender_id": "my_user_id_123", "content": "我是卖家，我发的消息"},  # 自己的消息
        {"sender_id": "other_user_001", "content": "能便宜点吗？"},
    ]
    
    for msg in test_messages:
        reply = handler.get_reply(msg['content'], msg['sender_id'])
        if handler.is_my_message(msg['sender_id']):
            print(f"❌ 跳过自己的消息: {msg['content']}")
        elif reply:
            print(f"📩 收到: {msg['content']}")
            print(f"💬 回复: {reply}\n")
        else:
            print(f"📩 收到: {msg['content']}")
            print(f"💬 无匹配规则，不回复\n")