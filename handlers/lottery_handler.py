import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, AsyncGenerator
from astrbot.api.event import AstrMessageEvent
from astrbot.api import logger
from .base_handler import BaseCommandHandler


@dataclass
class LotterySession:
    """单个抽奖会话的状态"""
    state: str = "IDLE"  # IDLE, WAITING_FOR_CODES, READY, ACTIVE
    prizes: List[str] = field(default_factory=list)
    probability: float = 0.0
    participated_users: Set[str] = field(default_factory=set)
    admin_id: Optional[str] = None
    lottery_id: Optional[str] = None
    expected_count: int = 0
    group_id: str = ""


class LotteryHandler(BaseCommandHandler):
    """
    抽奖系统处理器 - 支持多群并发、会话隔离
    """
    def __init__(self, plugin_instance):
        super().__init__(plugin_instance)
        # 以 group_id 为键存储各群的抽奖会话
        self.sessions: Dict[str, LotterySession] = {}
        # 管理员ID到群组ID的映射，用于私聊兑换码路由
        self.admin_to_group: Dict[str, str] = {}

    def get_command_handlers(self) -> Dict[str, callable]:
        return {
            'lottery_setup': self.handle_setup_lottery,
            'lottery_start': self.handle_start_lottery,
            'lottery_stop': self.handle_stop_lottery,
            'lottery_prob': self.handle_set_prob,
            'lottery_draw': self.handle_draw,
        }

    def _get_group_id(self, event: AstrMessageEvent) -> Optional[str]:
        """获取群组ID，私聊返回None"""
        try:
            group_id = event.get_group_id()
            return str(group_id) if group_id else None
        except Exception:
            return None

    def _get_session(self, group_id: str) -> LotterySession:
        """获取或创建群组的抽奖会话"""
        if group_id not in self.sessions:
            self.sessions[group_id] = LotterySession(group_id=group_id)
        return self.sessions[group_id]

    async def handle_setup_lottery(self, event: AstrMessageEvent, count: int, prob: float) -> AsyncGenerator:
        """设置抽奖配置"""
        group_id = self._get_group_id(event)
        if not group_id:
            yield event.plain_result("❌ 抽奖功能仅支持在群组中使用")
            return

        session = self._get_session(group_id)

        if session.state != "IDLE":
            yield event.plain_result(
                f"❌ 当前群已有活动正在进行或配置中 (状态: {session.state}, ID: {session.lottery_id})\n"
                f"请先使用 /停止抽奖 结束当前活动。"
            )
            return

        try:
            count = int(count)
            prob = float(prob)
        except ValueError:
            yield event.plain_result("❌ 参数错误，请输入: /设置抽奖 [数量] [概率]\n例如: /设置抽奖 10 0.5")
            return

        if count <= 0:
            yield event.plain_result("❌ 奖品数量必须大于0")
            return

        if not (0 <= prob <= 1):
            yield event.plain_result("❌ 概率必须在 0 到 1 之间 (例如 0.5 代表 50%)")
            return

        admin_id = event.get_sender_id()
        lottery_id = str(random.randint(1000, 9999))

        # 更新会话状态
        session.admin_id = admin_id
        session.state = "WAITING_FOR_CODES"
        session.prizes = []
        session.participated_users.clear()
        session.probability = prob
        session.lottery_id = lottery_id
        session.expected_count = count

        # 记录管理员到群组的映射
        self.admin_to_group[admin_id] = group_id

        yield event.plain_result(
            f"⚙️ 抽奖配置已初始化 (ID: {lottery_id})\n"
            f"📊 目标数量: {count}, 概率: {prob*100:.1f}%\n"
            f"📩 请管理员查收私聊，发送 {count} 个兑换码。"
        )

        msg = f"【抽奖配置 - ID: {lottery_id}】\n请发送 {count} 个兑换码奖品：\n每行一个兑换码\n系统将核对数量。"
        await self.plugin._send_private_message(event, admin_id, msg)

    async def handle_start_lottery(self, event: AstrMessageEvent) -> AsyncGenerator:
        """开启抽奖活动"""
        group_id = self._get_group_id(event)
        if not group_id:
            yield event.plain_result("❌ 抽奖功能仅支持在群组中使用")
            return

        session = self._get_session(group_id)

        if session.state != "READY":
            if session.state == "IDLE":
                yield event.plain_result("❌ 当前群没有配置好的抽奖活动。请先使用 /设置抽奖 进行配置。")
            elif session.state == "WAITING_FOR_CODES":
                yield event.plain_result("❌ 尚未录入奖品。请管理员完成私聊配置。")
            elif session.state == "ACTIVE":
                yield event.plain_result(f"❌ 活动已在进行中 (ID: {session.lottery_id})。")
            return

        session.state = "ACTIVE"
        prize_count = len(session.prizes)

        announce_msg = f"""🎉 抽奖活动正式开始！(ID: {session.lottery_id})
🎁 奖品数量: {prize_count}
🎲 中奖概率: {session.probability*100:.1f}%

📝 参与教程:
发送 /我要抽奖 即可参与本群抽奖"""

        yield event.plain_result(announce_msg)

    async def handle_stop_lottery(self, event: AstrMessageEvent) -> AsyncGenerator:
        """停止抽奖活动"""
        group_id = self._get_group_id(event)
        if not group_id:
            yield event.plain_result("❌ 抽奖功能仅支持在群组中使用")
            return

        session = self._get_session(group_id)

        if session.state == "IDLE":
            yield event.plain_result("❌ 当前群没有正在进行的抽奖活动")
            return

        old_id = session.lottery_id
        old_admin = session.admin_id

        # 清理管理员映射
        if old_admin and old_admin in self.admin_to_group:
            del self.admin_to_group[old_admin]

        # 重置会话状态
        session.state = "IDLE"
        session.prizes = []
        session.participated_users.clear()
        session.lottery_id = None
        session.admin_id = None

        yield event.plain_result(f"🛑 抽奖活动 (ID: {old_id}) 已停止！")

    async def handle_admin_message(self, event: AstrMessageEvent) -> AsyncGenerator:
        """处理管理员的私聊消息（接收兑换码）"""
        sender_id = event.get_sender_id()

        # 通过管理员映射找到对应的群组
        group_id = self.admin_to_group.get(sender_id)
        if not group_id:
            return

        session = self.sessions.get(group_id)
        if not session or session.state != "WAITING_FOR_CODES":
            return

        if sender_id != session.admin_id:
            return

        message_text = event.message_str
        codes = [line.strip() for line in message_text.split('\n') if line.strip()]

        if not codes:
            yield event.plain_result("❌ 未检测到有效的兑换码，请重新发送")
            return

        session.prizes = codes
        current_count = len(session.prizes)

        msg = f"✅ 已接收 {current_count} 个兑换码。"

        if current_count != session.expected_count:
            msg += f"\n⚠️ 注意：数量与配置 ({session.expected_count}) 不一致，已按实际接收数量更新配置。"

        msg += f"\n⚙️ 配置就绪 (ID: {session.lottery_id})\n👉 请在群组中发送 /开始抽奖 以正式开启活动。"
        session.state = "READY"

        yield event.plain_result(msg)

    async def handle_set_prob(self, event: AstrMessageEvent, prob: float) -> AsyncGenerator:
        """设置中奖概率"""
        group_id = self._get_group_id(event)
        if not group_id:
            yield event.plain_result("❌ 抽奖功能仅支持在群组中使用")
            return

        session = self._get_session(group_id)

        try:
            prob = float(prob)
            if not (0 <= prob <= 1):
                yield event.plain_result("❌ 概率必须在 0 到 1 之间 (例如 0.5 代表 50%)")
                return

            session.probability = prob
            yield event.plain_result(f"✅ 中奖概率已更新为: {session.probability*100:.1f}%")
        except ValueError:
            yield event.plain_result("❌ 请输入有效的数字")

    async def handle_draw(self, event: AstrMessageEvent, lottery_id: str = "") -> AsyncGenerator:
        """用户参与抽奖"""
        group_id = self._get_group_id(event)
        if not group_id:
            yield event.plain_result("❌ 抽奖功能仅支持在群组中参与")
            return

        session = self.sessions.get(group_id)

        # 检查当前群是否有活动
        if not session or session.state == "IDLE":
            yield event.plain_result("❌ 当前群没有正在进行的抽奖活动")
            return

        if session.state == "WAITING_FOR_CODES":
            yield event.plain_result("⚠️ 抽奖活动正在配置奖品中，请稍候！配置完成后会通知大家。")
            return

        if session.state == "READY":
            yield event.plain_result("⚠️ 抽奖活动尚未开始，请等待管理员开启。")
            return

        if session.state != "ACTIVE":
            yield event.plain_result("❌ 当前群没有正在进行的抽奖活动")
            return

        # 可选的ID验证（用户可以指定ID确认）
        if lottery_id and lottery_id != session.lottery_id:
            yield event.plain_result(f"❌ 错误的抽奖ID。当前活动ID为: {session.lottery_id}")
            return

        user_id = event.get_sender_id()
        if user_id in session.participated_users:
            yield event.plain_result("🚫 您已经参与过本次抽奖了，每人限一次哦")
            return

        session.participated_users.add(user_id)

        if not session.prizes:
            yield event.plain_result("❌ 手慢了，奖品已派发完毕！")
            return

        if random.random() < session.probability:
            prize = session.prizes.pop(0)

            success_msg = f"🎉 恭喜中奖！(活动ID: {session.lottery_id})\n🎁 您的兑换码: {prize}\n请妥善保管。"
            try:
                sent = await self.plugin._send_private_message(event, user_id, success_msg)
                if sent:
                    yield event.plain_result("✅ 恭喜！中奖结果已通过私聊发送，请注意查收！")
                else:
                    yield event.plain_result("✅ 恭喜中奖！(私聊发送失败，请主动联系管理员)")
            except Exception as e:
                logger.error(f"发送中奖私聊失败: {e}")
                yield event.plain_result(f"✅ 恭喜中奖！(发送通知出错，请联系管理员)")
        else:
            yield event.plain_result("💔 很遗憾，本次未中奖，下次好运！")
