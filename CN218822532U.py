import cv2
import numpy as np


class FlowAlgo:
    """流量检测算法
    """
    y_min_scale: int = 0  # 标尺最低刻度对应的像素y坐标
    y_max_scale: int = 0  # 标尺最高刻度对应的像素y坐标
    Q_min: float = 0.0  # 标尺最低刻度的流量
    Q_max: float = 1.0  # 标尺最高刻度的流量

    def observe_flow(self, img: np.ndarray) -> float:
        """观察流体的瞬时流量
        Args:
            img: np.ndarray - 流体流动的图像 (H,W,3) dtype uint8
        Returns:
            Q: 瞬时流量 m³/s
        """
        # ==========1.检查输入==========
        if not isinstance(img, np.ndarray) or img.ndim != 3 or img.shape[2] != 3:
            raise TypeError("Input image must be a numpy array with shape (height, width, 3)")

        # ==========2.定位浮球的y坐标==========
        # TODO: 根据浮球的特征，调整定位方法
        gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
        blur = cv2.GaussianBlur(gray, (5, 5), 1.5)
        # 黑色浮球：二值反相
        _, thresh = cv2.threshold(blur, 60, 255, cv2.THRESH_BINARY_INV)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        ball_cy = None  # 浮球的y坐标
        for cnt in contours:
            area = cv2.contourArea(cnt)  # 计算轮廓面积
            # 面积筛一遍
            if area < 20 or area > 800:
                continue
            # 圆形度筛一遍
            perimeter = cv2.arcLength(cnt, True)  # 计算轮廓周长
            if perimeter < 1e-3:
                continue
            circularity = 4 * np.pi * area / (perimeter ** 2)  # 圆形度 = 4π*面积/周长^2，标准圆是1.0
            if circularity > 0.7:
                M = cv2.moments(cnt)  # m00: 轮廓面积; m01: 轮廓的y矩; m10: 轮廓的x矩
                ball_cy = int(M["m01"] / M["m00"])
                break
        if ball_cy is None:
            # 没有识别到浮球，流量为0
            return 0.0

        # ==========3.计算瞬时流量==========
        # TODO: 根据实际情况调整流量计算公式
        Q = np.interp(ball_cy, [self.y_min_scale, self.y_max_scale], [self.Q_min, self.Q_max])  # 瞬时流量
        return Q

