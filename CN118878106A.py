import math

"""
1.给定值
    Q_额定: 鼓风机额定风量，m³/min
    n_额定: 鼓风机额定转速，rpm
    p: 鼓风机电机的极对数
    T_0 = 293: 标准状态下的进气的绝对温度，20℃，294K
    p_0: 标准状态下的进气的绝对压力，101.3kPa

2.测定值
    w: 某一时刻的入水流量，m³/min
    p_s: 使用状态下的进气的进气压力，由压力传感器测量
    T_s = 273 + t_s: 使用状态下的进气的绝对温度，K
    f_s: 鼓风机的模糊供电频率，Hz

3.计算值
    Q_s: 使用 状态下鼓风机的模糊鼓风机风量，m³/min
    n_s = 120 * f_s / p: 鼓风机的转速，rpm
    Q_0 = GWR * w: 标准 状态下鼓风机的模糊容积流量，m³/min
    n_所需 = n_额定 * Q_s / Q_额定: 鼓风机所需转速，rpm
    f = p * n_所需 / 120: 所需的鼓风机频率，Hz
    ds: 使用状态下的空气含湿量，kg[水蒸气]/kg[干空气]
    Q_s = Q_额定 * n_s / n_额定: 使用 状态下的模糊鼓风机风量，m³/min

其他：
    Q_real: 实际的鼓风机风量，无法准确得知，m³/min
    P_ac = Q_s / Q_real: 使用状态下的模糊鼓风机风量Q_s与实际的鼓风机风量Q_real存在一定比例的误差，模糊比例值为P_ac

公式1.空气含湿量：根据进气温度、相对湿度、进气压力，计算出空气含湿量
    p_sat = 0.61078 * math.exp((17.27 * t_s) / (t_s + 237.3)): 饱和水蒸气分压（kPa），Tetens经验公式，根据空气的温度计算空气饱和水蒸气分压
    ds = 0.622 * p_sat / (p_s - p_sat): 空气含湿量，kg[水蒸气]/kg[干空气]

公式2.气水比：根据历史数据，计算对应的历史时刻下的气水比
    Q_0 = Q_s * T_0 * p_s / (T_s * p_0 * (1+ds))  # 历史数据对应的历史时刻标准状态下的曝气量Q_0 (m³/min)
    GWR = Q_0 / w: 历史数据对应的历史时刻下的气水比

公式3.鼓风机频率：根据预测出的所需的模糊气水比，反推所需鼓风机频率，Hz
    GWR: 预测出的所需的模糊气水比
    Q_0 = GWR * w: 标准状态下所需的曝气量，m³/min
    Q_s = Q_0 * (T_s * p_0 * (1+ds)) / (T_0 * p_s): 使用状态下所需的曝气量，m³/min
    n_所需 = n_额定 * Q_s / Q_额定: 使用状态下所需的鼓风机转速，rpm
    f = p * n_所需 / 120: 所需的鼓风机频率，Hz
"""


class AerationAlgo:
    """曝气算法
    """

    T0 = 293.0  # 标准状态温度，K
    p0 = 101.3  # 标准状态压力，kPa

    n_rated = 1450  # 鼓风机额定转速，rpm
    q_rated = 10.0  # 鼓风机额定风量，m³ / min
    pole_pairs = 2  # 鼓风机电机极对数
    n_min = 400.0  # 鼓风机允许最小转速，rpm
    f_min = 20.0  # 鼓风机变频器最小输出频率，Hz
    f_max = 50.0  # 鼓风机变频器最大输出频率，Hz

    @staticmethod
    def calc_air_humidity(ts: float, phi: float, ps: float) -> float:
        """计算空气含湿量
        Args:
            ts: float，使用状态进气温度，℃
            phi: float，相对湿度，0~1
            ps: float，使用状态进气压力，kPa
        Returns:
            float: 空气含湿量，kg[水蒸气]/kg[干空气]
        """
        p_sat = 0.61078 * math.exp((17.27 * ts) / (ts + 237.3))  # 饱和水蒸气分压（kPa），Tetens经验公式，根据空气的温度计算空气饱和水蒸气分压
        pv = phi * p_sat  # 水蒸气分压 = 相对湿度 * 饱和水蒸气分压，kPa
        if ps - pv <= 1e-6:  # 使用状态进气压力 应该显著大于 使用状态进气压力中的水蒸气分压
            raise ValueError("压力/湿度参数不合理，使用状态进气压力 未显著大于 水蒸气分压")
        ds = 0.622 * pv / (ps - pv)  # 空气含湿量 = 0.622 * 水蒸气分压 / 干空气分压 = kg[水蒸气]/kg[干空气]
        return ds

    def calc_aer_gwr(self, fs: float, ts: float, ps: float, phi: float, w: float)-> float:
        """计算模糊气水比
        Args:
            fs: float，供电频率，Hz
            ts: float，使用状态进气温度，℃
            ps: float，使用状态进气压力，kPa
            phi: float，相对湿度，0~1
            w: float，入水流量，m³/min
        Returns:
            float: 气水比
        """
        Ts = 273.0 + ts  # 使用状态进气绝对温度，K

        # 1.计算使用状态风量，f(供电频率，电机极对数，鼓风机额定风量，鼓风机额定转速)
        ns = 120.0 * fs / self.pole_pairs  # 风机同步转速（rpm）= 120 * 供电频率 / 电机极对数
        Qs = self.q_rated * ns / self.n_rated  # 使用状态风量 = 鼓风机额定风量 * 风机同步转速 / 鼓风机额定转速

        # 2.计算空气含湿量，f(使用状态温度，相对湿度，使用状态进气压力)
        ds = self.calc_air_humidity(ts, phi, ps)

        # 3.标准状态曝气量，f(标准状态温度，使用状态压力，使用状态风量，含湿量)
        # 标准状态曝气量 = 使用状态风量 * 标准状态温度 * 使用状态压力 / (使用状态温度 * 标准状态压力 * (1 + 含湿量))
        Q0 = Qs * self.T0 * ps / ( Ts * self.p0 * (1.0 + ds) )  # 标准状态曝气量，m³/min

        # 4.计算模糊气水比，f(入水流量，标准状态曝气量)
        gwr = Q0 / w  # 气水比 = 标准状态曝气量 / 入水流量

        return gwr

    @staticmethod
    def predict_aer_gwr(Ts: float, ps: float, fs: float, w: float, ds: float, do: float, cod_in: float,
                        cod_out: float, t_s: float, tn_in: float, nh3n_in: float, mlss: float) -> float:
        """预测模糊气水比
        Args:
            Ts: float, 使用状态进气绝对温度，K
            ps: float, 使用状态进气压力，kPa
            fs: float, 鼓风机频率，Hz
            w: float, 进水流量，m³/min
            ds: float, 空气含湿量，kg[水蒸气]/kg[干空气]
            do: float, 溶解氧，mg/L
            cod_in: float, 进水COD，mg/L
            cod_out: float, 出水COD，mg/L
            t_s: float, 生化池水温，℃
            tn_in: float, 进水总氮浓度，mg/L
            nh3n_in: float, 进水氨氮浓度，mg/L
            mlss: float, 污泥浓度，g/L
        Returns:
            float: 气水比
        """
        # TODO: 调用预测模型预测模糊气水比
        pass

    def calc_blower_freq(self, gwr: float, w: float, ts: float, phi: float, ps: float) -> float:
        """根据预测出的所需的模糊气水比，反推所需鼓风机频率
        Args:
            gwr: float, 预测模糊气水比
            w: float, 进水流量，m³/min
            ts: float, 使用状态进气温度，K
            phi: float, 相对湿度，0~1
            ps: float, 使用状态进气压力，kPa
        Returns:
            float: 所需鼓风机频率，Hz
        """
        Ts = 273.0 + ts  # 使用状态进气温度，K

        # 1.计算标准状态下所需的曝气量
        Q0 = gwr * w  # 标准状态下所需的曝气量，m³/min

        # 2.计算使用状态下所需的曝气量
        ds = self.calc_air_humidity(ts, phi, ps)  # 空气含湿量，kg[水蒸气]/kg[干空气]
        Qs = Q0 * (Ts * self.p0 * (1 + ds)) / self.T0 * ps  # 所需的曝气量，m³/min

        # 3.计算所需的鼓风机转速
        n_need = self.n_rated * Qs / self.q_rated  # 所需的鼓风机转速，rpm
        n_need = max(self.n_min, n_need)  # 转速限幅

        # 4.计算所需鼓风机频率
        f_out = self.pole_pairs * n_need / 120  # 所需鼓风机频率，Hz
        f_out = max(self.f_min, min(f_out, self.f_max))  # 频率限幅

        return f_out
