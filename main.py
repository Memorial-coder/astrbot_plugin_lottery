import asyncio
import json
from typing import Dict, List, Optional, Any, Callable, Tuple, AsyncGenerator
from dataclasses import dataclass, asdict
from enum import Enum
import random
import time
from pathlib import Path
import functools

from astrbot.api.all import *
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.event.filter import PermissionType, EventMessageType
from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import AiocqhttpMessageEvent

# 导入自定义模块
from .handlers.lottery_handler import LotteryHandler


def handle_plugin_exception(operation_name: str):
    """
    异常处理装饰器，用于包装命令处理函数
    
    Args:
        operation_name: 操作名称
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(self, event: AstrMessageEvent, *args, **kwargs):
            try:
                # 检查插件是否已初始化
                if not await self.ensure_initialized():
                    yield event.plain_result(f"⚠️ {operation_name}失败: 插件正在初始化，请稍后重试")
                    return
                    
                async for result in func(self, event, *args, **kwargs):
                    yield result
            except Exception as e:
                logger.error(f"{operation_name}失败: {e}")
                # 向用户发送错误消息
                yield event.plain_result(f"❌ {operation_name}失败: {str(e)}")
        return wrapper
    return decorator


@register("astrbot_plugin_lottery", "Lottery", "1.0.0", "AstrBot 抽奖插件 - 支持兑换码配置与发放")
class LotteryPlugin(Star):
    """
    AstrBot 抽奖插件
    """
    
    def __init__(self, context: Context, config: Dict[str, Any] = None):
        super().__init__(context)
        self.context = context
        self.plugin_config = config or {}
        
        # 基础路径
        self.data_dir = Path("data/astrbot_plugin_lottery")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        
        # 状态标记
        self.is_initialized = False
        self.initialization_error = None
        self.start_time = time.time()
        
        # 处理器
        self.lottery_handler: Optional[LotteryHandler] = None
        
        # 初始化任务
        self._init_task = asyncio.create_task(self.initialize_plugin())
        
        logger.info("抽奖插件初始化已启动")
    
    def _init_command_handlers(self):
        """
        初始化命令处理器
        """
        try:
            # 创建处理器实例
            self.lottery_handler = LotteryHandler(self)
            logger.info("命令处理器初始化完成")
            
        except ImportError as e:
            logger.warning(f"命令处理器导入失败: {e}")
            self.lottery_handler = None
        except Exception as e:
            logger.error(f"命令处理器初始化失败: {e}")
            self.lottery_handler = None

    async def initialize_plugin(self):
        """
        初始化插件
        """
        try:
            logger.info("=" * 50)
            logger.info("🚀 开始初始化抽奖插件...")
            logger.info("=" * 50)
            
            # 确保数据目录存在
            self.data_dir.mkdir(parents=True, exist_ok=True)
            
            # 初始化命令处理器
            self._init_command_handlers()
            
            self.is_initialized = True
            logger.info("✅ 抽奖插件初始化成功")
            
        except Exception as e:
            logger.error(f"初始化失败: {e}")
            self.is_initialized = False
            self.initialization_error = e

    async def ensure_initialized(self):
        """确保插件已初始化"""
        if not self.is_initialized:
            await self.initialize_plugin()

    # ==================== 私聊消息发送 ====================

    async def _send_private_message(self, event: AstrMessageEvent, user_id: str, message: str) -> bool:
        """
        发送私聊消息的抽象方法
        
        Args:
            event: 消息事件对象
            user_id: 目标用户ID
            message: 消息内容
            
        Returns:
            bool: 是否发送成功
        """
        try:
            platform_name = event.get_platform_name()
            
            # 使用平台适配器模式来处理不同平台
            platform_handlers = {
                "aiocqhttp": self._send_private_message_aiocqhttp,
                # 这里可以轻松添加其他平台支持
            }
            
            handler = platform_handlers.get(platform_name)
            if handler:
                return await handler(event, user_id, message)
            else:
                logger.warning(f"平台 {platform_name} 暂不支持私聊发送")
                return False
                
        except Exception as e:
            logger.error(f"私聊发送失败: {e}")
            return False

    async def _send_private_message_aiocqhttp(self, event: AstrMessageEvent, user_id: str, message: str) -> bool:
        """
        在 aiocqhttp 平台发送私聊消息
        """
        try:
            if isinstance(event, AiocqhttpMessageEvent):
                client = event.bot
                await client.api.call_action('send_private_msg', 
                                            user_id=user_id, 
                                            message=message)
                logger.info(f"成功发送私聊消息给用户 {user_id}")
                return True
            else:
                logger.warning("事件类型不匹配")
                return False
        except Exception as e:
            logger.error(f"aiocqhttp私聊发送失败: {e}")
            return False

    # ==================== 抽奖系统 ====================

    @filter.command("设置抽奖")
    @filter.permission_type(PermissionType.ADMIN)
    async def lottery_setup(self, event: AstrMessageEvent, count: int, prob: float) -> AsyncGenerator:
        """
        设置抽奖配置
        Args:
            count: 奖品数量
            prob: 中奖概率 (0-1)
        """
        if self.lottery_handler:
            async for result in self.lottery_handler.handle_setup_lottery(event, count, prob):
                yield result
        else:
            yield event.plain_result("❌ 抽奖处理器未初始化")

    @filter.command("开始抽奖")
    @filter.permission_type(PermissionType.ADMIN)
    async def lottery_start(self, event: AstrMessageEvent) -> AsyncGenerator:
        """开启已配置就绪的抽奖活动（管理员）"""
        if self.lottery_handler:
            async for result in self.lottery_handler.handle_start_lottery(event):
                yield result
        else:
            yield event.plain_result("❌ 抽奖处理器未初始化")


    @filter.command("停止抽奖")
    @filter.permission_type(PermissionType.ADMIN)
    async def lottery_stop(self, event: AstrMessageEvent) -> AsyncGenerator:
        """停止抽奖活动（管理员）"""
        if self.lottery_handler:
            async for result in self.lottery_handler.handle_stop_lottery(event):
                yield result
        else:
            yield event.plain_result("❌ 抽奖处理器未初始化")

    @filter.command("我要抽奖")
    async def lottery_draw(self, event: AstrMessageEvent, lottery_id: str = "") -> AsyncGenerator:
        """
        参与抽奖
        Args:
            lottery_id: 抽奖活动ID (可选)
        """
        if self.lottery_handler:
            async for result in self.lottery_handler.handle_draw(event, lottery_id):
                yield result
        else:
            yield event.plain_result("❌ 抽奖处理器未初始化")

    @filter.event_message_type(EventMessageType.PRIVATE_MESSAGE)
    async def on_private_message(self, event: AstrMessageEvent):
        """监听私聊消息，用于接收兑换码"""
        if self.lottery_handler:
            sender_id = event.get_sender_id()
            # 检查发送者是否在等待发送兑换码的管理员列表中
            if sender_id in self.lottery_handler.admin_to_group:
                async for result in self.lottery_handler.handle_admin_message(event):
                    yield result

    async def terminate(self):
        """
        插件卸载时的清理工作
        """
        logger.info("抽奖插件已卸载")
