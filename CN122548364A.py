import datetime
import pandas as pd
import numpy as np
from enum import Enum


class ACTIVE_ASSESSMENT(Enum):
    """主动测试状态"""
    ON = 1  # 开启扰动
    OFF = 2  # 测试结束
    PROCESSING = 3  # 正在测试


class PHAlgo:
    """pH探头健康评估算法"""

    M_scale = 100.0  # 量化放大系数，变成0-100的分数
    D_max = 0.15  # 多个pH探头相互之间允许的最大偏差
    min_decay_hours = 24  # 主动测试在这个时间范围内，主动权重更高
    max_decay_hours = 168  # 主动测试在这个时间范围外，主动权重为0
    ACTIVE_ASSESSMENT_CYCLE = 7  # 主动测试周期（天）
    ACTIVE_ASSESSMENT_STATUS = ACTIVE_ASSESSMENT.OFF  # 主动测试状态
    active_start_time: datetime.datetime = None  # 最近一次主动测试开始的时间戳
    active_end_time: datetime.datetime = None  # 最近一次主动测试完成的时间戳
    dosing_time = None  # 主动测试的加药时间
    wait_time = datetime.timedelta(minutes=10)  # 主动测试加药后的等待时间
    delta_mu: float  # 药剂投加预设增量
    theta: float  # 方向修正系数，酸性药剂 = -1，碱性药剂 = 1
    K_ref: float  # 全新探头基准增益
    T_resp: float  # 实测响应时间（达到90 % 变化量）
    T_ref: float  # 基准响应时间
    omega: float  # 时间惩罚系数


    def passive_assessment(self, dosage: pd.Series, ph: pd.Series, ph_others: pd.DataFrame = None) -> float:
        """被动机制
        Args:
            dosage: 药剂投加量
            ph: 目标探头pH值
            ph_others: 其他探头pH值（可选）
        Returns:
            float: 被动综合健康度
        """
        # =============1.pH值应该跟着药剂投加量变化=============
        # 一阶差分处理
        dosage_diff = dosage.diff()  # 药剂投加量
        ph_diff = ph.diff()  # pH值
        # 皮尔逊相关系数
        coupling_correlation = dosage_diff.corr(ph_diff)
        # 量化放大
        coupling_health_score = self.M_scale * abs(coupling_correlation)  # 耦合健康分值

        # 如果没有其他探头数据，则直接返回耦合健康分值
        if ph_others is None:
            return coupling_health_score

        # =============2.多个pH探头的测量值应该一致=============
        # 计算多个探头的平均值
        pH_others_mean = np.mean(ph_others, axis=1)
        # 计算目标探头是否偏离多个探头的平均值
        D_list = np.abs(ph - pH_others_mean)  # 瞬时偏离度
        D_bar = np.mean(D_list)  # 平均偏离度
        # 去掉量纲，量化放大
        ph_consistency = self.M_scale * np.maximum(0.0, 1.0 - D_bar / self.D_max)  # 横向协同健康分值

        # =============3.融合成单一评估指标=============
        # 加权融合
        passive_score = 0.6 * coupling_health_score + 0.4 * ph_consistency  # 被动综合健康度

        return passive_score

    def active_assessment(self, passive_score, ph_start, ph_stable):
        """主动机制：主动扰动pH探头健康评估
        Args:
            passive_score: 被动综合健康度
            ph_start: 扰动前pH稳定值
            ph_stable: 扰动后pH稳定值
        Returns:
            float: K_act, S_gain, Stime, H_act
        """
        # ============1.判断主动测试的开启条件是否满足============
        # 1.1.处于关闭状态才需要开启
        is_off = self.ACTIVE_ASSESSMENT_STATUS == ACTIVE_ASSESSMENT.OFF
        # 1.2.被动健康度太低
        is_low = passive_score < 60
        # 1.3.到了主动测试例行周期
        is_time = (datetime.datetime.now() - self.active_start_time).days >= self.ACTIVE_ASSESSMENT_CYCLE

        # 满足
        if is_off and (is_low or is_time):
            self.ACTIVE_ASSESSMENT_STATUS = ACTIVE_ASSESSMENT.ON  # 启动主动机制测试
        # 不满足
        if self.ACTIVE_ASSESSMENT_STATUS == ACTIVE_ASSESSMENT.OFF:
            return None

        # ============2.往污水中稍微加点药，用来看探头测出的pH值有没有跟着变============
        if self.ACTIVE_ASSESSMENT_STATUS == ACTIVE_ASSESSMENT.ON:
            # TODO: 向现场加药设备发送控制指令
            self.dosing_time = datetime.datetime.now()
            self.ACTIVE_ASSESSMENT_STATUS = ACTIVE_ASSESSMENT.PROCESSING

        # ============3.观察pH探头的反应============
        # 等待药物作用一段时间
        if datetime.datetime.now() - self.dosing_time < self.wait_time:
            return None

        # 测得准不准
        S_gain = 0.0  # 灵敏度健康分
        K_act = self.theta * (ph_stable - ph_start) / self.delta_mu  # 实际过程增益
        if K_act > 0:
            ratio = K_act / self.K_ref
            S_gain = 100 * min(1.0, ratio)

        # 反应快不快
        Stime = 100 * np.maximum(0.0, 1 - self.omega * (self.T_resp - self.T_ref) / self.T_ref)  # 响应速度健康分

        # ============4.融合成单一评估指标============
        H_act = 0.5 * S_gain + 0.5 * Stime  # 主动机制综合健康度

        self.ACTIVE_ASSESSMENT_STATUS = ACTIVE_ASSESSMENT.OFF  # 主动测试完成
        self.active_end_time = datetime.datetime.now()  # 记录完成时间

        return H_act

    def determine_health_level(self, H_pass, H_act) -> tuple[str, str]:
        """自适应加权融合，确定健康等级
        Args:
            H_pass: 被动综合健康度
            H_act: 主动综合健康度
        Returns:
            tuple: health_level: 健康等级, advice: 处置建议
        """

        # =============1.主动测试完成太久之后，主动测试分数就失效了=============
        delta_hour = (datetime.datetime.now() - self.active_end_time).total_seconds() / 3600  # 距离上次主动测试的小时数
        # 刚完成
        if delta_hour < self.min_decay_hours:
            w_act = 0.7
            w_pass = 0.3
        # 太久了
        elif delta_hour >= self.max_decay_hours:
            w_act = 0.0
            w_pass = 1.0
        # 不算久
        else:
            ratio = (delta_hour - self.min_decay_hours) / (self.max_decay_hours - self.min_decay_hours)  # 线性衰减
            w_act = 0.7 * (1 - ratio)
            w_pass = 1.0 - w_act

        # 根据时效性融合成单一评估指标
        H_total = w_act * H_act + w_pass * H_pass  # 综合健康度分数

        # =============2.按分数档给出建议=============
        # 90分以上：优秀
        if H_total > 90:
            level = "健康度较优"  # 健康等级
            advice = "维持常规监测频率，仅持续跟踪被动监测数据即可"  # 处置建议
        # 75-90分：良好
        elif 75 <= H_total <= 90:
            level = "健康度良好"  # 健康等级
            advice = "建议在7天内安排例行清洗与校准，及时消除轻微污染或漂移隐患"  # 处置建议
        # 50-75分：一般
        elif 50 < H_total < 75:
            level = "健康度欠佳"  # 健康等级
            advice = "要求在48小时内执行pH探头化学清洗、斜率校准及电极性能全面排查"  # 处置建议
        # <=50分：较差
        else:
            level = "健康度极差"  # 健康等级
            advice = "立即发出红色预警，要求现场工作人员立即停用pH探头并进行更换，同时自动切换至冗余pH探头或自主调整"  # 处置建议

        return level, advice
