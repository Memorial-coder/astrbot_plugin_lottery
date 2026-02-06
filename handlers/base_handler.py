from abc import ABC, abstractmethod
from typing import Optional, AsyncGenerator
import time
from astrbot.api.event import AstrMessageEvent
from astrbot.api import logger


class BaseCommandHandler(ABC):
    """
    命令处理器基类
    
    提供通用的功能和接口定义，所有具体的命令处理器都应继承此类
    """
    
    def __init__(self, plugin_instance):
        """
        初始化处理器
        
        Args:
            plugin_instance: 主插件实例，用于访问管理器和配置
        """
        self.plugin = plugin_instance
        
    @abstractmethod
    def get_command_handlers(self):
        """
        获取此处理器负责的命令映射
        
        Returns:
            Dict[str, callable]: 命令名到处理方法的映射
        """
        pass
    
    async def handle_error(self, event: AstrMessageEvent, error: Exception, operation: str = "操作") -> AsyncGenerator:
        """
        统一的错误处理
        
        Args:
            event: 消息事件对象
            error: 异常对象
            operation: 操作描述
        """
        logger.error(f"{operation}失败: {error}")
        yield event.plain_result(f"❌ {operation}失败: {str(error)}")
    
    async def ensure_plugin_initialized(self) -> bool:
        """
        确保插件已初始化
        
        Returns:
            bool: 是否初始化成功
        """
        try:
            await self.plugin.ensure_initialized()
            return True
        except Exception as e:
            logger.error(f"插件初始化失败: {e}")
            return False

