"""
抽奖插件

一个功能完整的抽奖活动插件，支持兑换码配置与发放、中奖概率设置等功能。

适配AstrBot和NapCat平台，提供完整的抽奖活动体验。

主要功能：
- 抽奖活动配置和管理
- 兑换码配置与私聊发放
- 中奖概率控制
- 管理员控制面板
- 数据持久化
- 活动统计

Author: 山萘
Version: 1.0.0
"""

__version__ = "1.0.0"
__author__ = "山萘"
__description__ = "抽奖插件 - 支持兑换码配置与发放、中奖概率设置、管理员控制"

# 导出主要类
from .main import LotteryPlugin

__all__ = ["LotteryPlugin"]
