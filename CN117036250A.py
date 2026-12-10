from typing import Tuple
import numpy as np
import cv2
from scipy.stats import norm


class FlocAlgo:
    """絮体沉降算法
    """
    P: float = 0.9  # 高斯正半轴内选取絮体的占比，0<P<1
    min_floc_area: int = 5  # 最小絮体像素面积，小于该值视为噪点过滤

    def observe_floc(self, img: np.ndarray) -> Tuple[float, float, float]:
        """算法计算得出沉降性能衡量参数指标，用作污水处理操作中加药量判断的依据。
        Args:
            img: np.ndarray - 污水处理管道中的RGB图像 (H,W,3) dtype uint8
        Returns:
            S_avg: 絮体面积均值
            mu: 图像上下层絮体连通区域数量比值
            fsp：Floc Settling Performance，衡量沉降性能的指标。
        """
        # =============1.检查输入===========
        if not isinstance(img, np.ndarray) or img.ndim != 3 or img.shape[2] != 3:
            raise TypeError("Input image must be a numpy array with shape (height, width, 3)")
        h, w = img.shape[:2]

        # =============2.识别絮体============

        # 2.1.灰度化处理
        gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)  # 灰度公式：Gray = 0.299*R + 0.587*G + 0.114*B
        gray_inv = 255 - gray  # 灰度反转

        # 2.2.二值化处理（niblack算法）
        window_size, k = 15, 0.2  # 邻域窗口大小（奇数），阈值计算参数
        img_float = gray_inv.astype(np.float32)
        mu = cv2.blur(img_float, (window_size, window_size))  # 局部均值 μ
        mu_sq = cv2.blur(img_float * img_float, (window_size, window_size))  # E[x^2]
        sigma = np.sqrt(np.maximum(mu_sq - mu * mu, 0))  # 标准差 σ = sqrt(E[x²] - (E[x])²)
        T = mu + k * sigma
        binary = (img_float > T).astype(np.float32)  # 大于阈值置1，否则0

        # 2.3.连通区域分析
        bin_u8 = (binary * 255).astype(np.uint8)
        # 絮体用8连通。标签0是背景，1~num_labels-1是各个絮体
        num_labels, label_matrix = cv2.connectedComponents(bin_u8, connectivity=8)

        # =============3.观察絮体的特征============
        # 3.1.计算每个絮体的面积、重心
        areas = []  # 每个絮体的面积
        mid_h = h / 2  # 图像高度的一半，用于判断絮体在上层还是下层
        count_up = 0  # 上层絮体数量
        count_down = 0  # 下层絮体数量

        for label_id in range(1, num_labels):
            # 计算连通域的矩
            mask = (label_matrix == label_id).astype(np.uint8)
            M = cv2.moments(mask)
            # 这块絮体的像素总数太小就跳过
            if M["m00"] < 1e-6 or M["m00"] < self.min_floc_area:
                continue
            areas.append(M["m00"])  # 絮体面积
            # 重心y坐标 = y坐标求和 / 像素数
            cy = M["m01"] / M["m00"]  # 重心y坐标
            # 判断重心在上层还是下层
            if cy < mid_h:
                count_up += 1
            else:
                count_down += 1

        # 没有检测到任何絮体就直接返回
        if len(areas) == 0:
            return 0.0, 0.0, 0.0

        # 3.2.统计絮体面积的高斯分布
        mu_areas = np.mean(areas)
        sigma_areas = np.std(areas, ddof=1)

        # =============4.计算衡量指标============
        # 4.1.絮体平均面积越大越好
        arg = (1 + self.P) / 2  # 只看高斯分布正半轴的占比为P的区间
        z0 = norm.ppf(arg)  # 分位数，Percent point function (inverse of `cdf`)
        phi = norm.pdf  # 标准正态概率密度函数，Probability density function
        cdf = norm.cdf  # 标准正态累积分布函数，Cumulative distribution function
        cond_mean = mu_areas + sigma_areas * (phi(0) - phi(z0)) / (cdf(z0) - cdf(0))  # 条件均值
        S_avg = cond_mean  # 絮体的面积均值

        # 4.2.絮体越往下沉越好
        mu = count_up / count_down if count_down > 0 else count_up / 1.0  # 图像上下层絮体数量比值，避免除0

        # 4.3.融合成单一指标
        mu = np.clip(mu, 1e-6, None)  # 限制下界，防止log(0)
        fsp = -S_avg * np.log(mu)  # 絮体沉降性能指标

        return S_avg, mu, fsp
