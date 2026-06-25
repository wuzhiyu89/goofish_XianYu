"""
闲鱼消息助手 - 主入口
提供统一的功能菜单，选择不同的运行模式
"""
import sys
import os

# 添加当前目录到 Python 路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def main():
    print("\n" + "="*60)
    print("🐟 闲鱼消息助手 v2.0")
    print("="*60)
    print("\n请选择运行模式:")
    print("   1. 简单消息监听模式")
    print("      - 实时监听消息")
    print("      - 区分交易通知和普通消息")
    print("      - 显示订单支付状态")
    print()
    print("   2. 自动回复模式")
    print("      - 包含模式1的所有功能")
    print("      - 自动回复买家消息")
    print("      - 支持关键词匹配")
    print()
    print("   3. 退出程序")
    print("="*60)
    
    while True:
        choice = input("\n请选择模式 (1-3): ").strip()
        
        if choice == "1":
            print("\n🚀 启动简单消息监听模式...")
            from xianyu_simple_helper import main as simple_main
            simple_main()
            break
        elif choice == "2":
            print("\n🚀 启动自动回复模式...")
            from xianyu_auto_reply import main as auto_reply_main
            auto_reply_main()
            break
        elif choice == "3":
            print("\n👋 程序退出")
            sys.exit(0)
        else:
            print("⚠️  无效选择，请输入 1-3 之间的数字")

if __name__ == '__main__':
    main()