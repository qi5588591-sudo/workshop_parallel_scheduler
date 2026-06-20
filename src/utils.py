# src/utils.py

"""
通用工具函数文件。

本文件存放：
1. 时间换算函数；
2. 并行作业时间计算函数；
3. 运输时间计算函数；
4. 设备创建函数；
5. CSV 保存函数；
6. 作业、移动、等待状态记录函数。
"""

import csv
import math
import os


# ============================================================
# 一、时间与持续时间工具
# ============================================================

def seconds_to_hms(seconds: int) -> str:
    """
    将秒转换为 HH:MM:SS 格式。
    """

    seconds = int(seconds)

    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60

    return f"{h:02d}:{m:02d}:{s:02d}"


def parallel_work_time(quantity: float, efficiency: float, device_num: int) -> int:
    """
    多台同类型设备并行分担同一道工序时的持续工作时间。

    参数：
    quantity:
        工程量，单位 m^3

    efficiency:
        单台设备作业效率，单位 m^3/h

    device_num:
        参与该工序的同类型设备数量

    返回：
    持续时间，单位秒，向上取整
    """

    if device_num <= 0:
        raise ValueError("device_num 必须大于 0")

    return math.ceil(quantity / (efficiency * device_num) * 3600)


def move_time(start_location: str, end_location: str, distance: dict, speed: float) -> int:
    """
    计算设备从 start_location 移动到 end_location 的运输时间。

    规则：
    1. 如果 start_location == end_location，说明在同一车间内部转移，运输时间为 0；
    2. 如果位置不同，则运输时间 = 距离 / 速度，并向上取整。
    """

    if start_location == end_location:
        return 0

    if (start_location, end_location) not in distance:
        raise KeyError(f"距离表中缺少 {start_location} 到 {end_location} 的距离")

    return math.ceil(distance[(start_location, end_location)] / speed)


# ============================================================
# 二、设备创建
# ============================================================

def create_devices(team_name: str, device_counts: dict):
    """
    根据设备数量生成具体设备列表。

    参数：
    team_name:
        "班组1" 或 "班组2"

    device_counts:
        设备数量字典

    返回：
    [
        {
            "id": "精密灌装机1-1",
            "type": "精密灌装机",
            "team": "班组1",
            "available": 0,
            "location": "班组1",
        },
        ...
    ]
    """

    if team_name == "班组1":
        team_id = "1"
    elif team_name == "班组2":
        team_id = "2"
    else:
        raise ValueError("team_name 只能是 '班组1' 或 '班组2'")

    devices = []

    for device_type, count in device_counts.items():
        for i in range(1, count + 1):
            devices.append({
                "id": f"{device_type}{team_id}-{i}",
                "type": device_type,
                "team": team_name,
                "available": 0,
                "location": team_name,
            })

    return devices


# ============================================================
# 三、记录等待、移动、作业三类状态
# ============================================================

def add_wait_record(timeline_records, device, location, start_time, end_time):
    """
    记录设备等待状态。
    """

    if end_time <= start_time:
        return

    timeline_records.append({
        "设备编号": device["id"],
        "状态": "等待",
        "位置/路径": location,
        "开始时间": seconds_to_hms(start_time),
        "结束时间": seconds_to_hms(end_time),
        "持续时间(s)": end_time - start_time,
        "关联工序": "-",
        "开始时间_s": start_time,
        "结束时间_s": end_time,
    })


def add_move_record(
    move_records,
    timeline_records,
    device,
    old_location,
    new_location,
    start_time,
    end_time,
    process_id
):
    """
    记录设备移动状态。
    """

    if end_time <= start_time:
        return

    duration = end_time - start_time

    move_records.append({
        "设备编号": device["id"],
        "出发位置": old_location,
        "到达位置": new_location,
        "出发时间": seconds_to_hms(start_time),
        "到达时间": seconds_to_hms(end_time),
        "转运耗时(s)": duration,
        "对应工序": process_id,
        "出发时间_s": start_time,
        "到达时间_s": end_time,
    })

    timeline_records.append({
        "设备编号": device["id"],
        "状态": "移动",
        "位置/路径": f"{old_location} -> {new_location}",
        "开始时间": seconds_to_hms(start_time),
        "结束时间": seconds_to_hms(end_time),
        "持续时间(s)": duration,
        "关联工序": process_id,
        "开始时间_s": start_time,
        "结束时间_s": end_time,
    })


def add_work_record(
    work_records,
    timeline_records,
    device,
    workshop,
    device_type,
    start_time,
    end_time,
    process_id
):
    """
    记录设备作业状态。
    """

    if end_time <= start_time:
        return

    duration = end_time - start_time

    work_records.append({
        "设备编号": device["id"],
        "起始时间": seconds_to_hms(start_time),
        "结束时间": seconds_to_hms(end_time),
        "持续工作时间(s)": duration,
        "工序编号": process_id,
        "车间": workshop,
        "设备类型": device_type,
        "起始时间_s": start_time,
        "结束时间_s": end_time,
    })

    timeline_records.append({
        "设备编号": device["id"],
        "状态": "作业",
        "位置/路径": workshop,
        "开始时间": seconds_to_hms(start_time),
        "结束时间": seconds_to_hms(end_time),
        "持续时间(s)": duration,
        "关联工序": process_id,
        "开始时间_s": start_time,
        "结束时间_s": end_time,
    })


def record_device_activity(
    device,
    workshop,
    device_type,
    process_id,
    process_start,
    duration,
    distance,
    speed,
    work_records,
    move_records,
    timeline_records
):
    """
    对单台设备的一次任务参与过程进行完整记录。

    包括：
    1. 等待；
    2. 移动；
    3. 作业；
    4. 更新设备状态。

    采用“准时到达”策略：
    如果设备需要跨车间移动，则让设备在作业开始时刚好到达目标车间。
    """

    old_location = device["location"]

    transport_duration = move_time(
        old_location,
        workshop,
        distance,
        speed
    )

    move_end_time = process_start
    move_start_time = process_start - transport_duration

    # 等待
    add_wait_record(
        timeline_records=timeline_records,
        device=device,
        location=old_location,
        start_time=device["available"],
        end_time=move_start_time
    )

    # 移动
    if transport_duration > 0:
        add_move_record(
            move_records=move_records,
            timeline_records=timeline_records,
            device=device,
            old_location=old_location,
            new_location=workshop,
            start_time=move_start_time,
            end_time=move_end_time,
            process_id=process_id
        )

    # 作业
    work_start_time = process_start
    work_end_time = process_start + duration

    add_work_record(
        work_records=work_records,
        timeline_records=timeline_records,
        device=device,
        workshop=workshop,
        device_type=device_type,
        start_time=work_start_time,
        end_time=work_end_time,
        process_id=process_id
    )

    # 更新设备状态
    device["available"] = work_end_time
    device["location"] = workshop


# ============================================================
# 四、CSV 保存工具
# ============================================================

def save_csv(rows, output_path, fieldnames):
    """
    保存普通 CSV 文件。

    参数：
    rows:
        行数据列表，每一行是 dict

    output_path:
        输出路径

    fieldnames:
        输出字段，必须包含“序号”
    """

    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:

        writer = csv.DictWriter(
            f,
            fieldnames=fieldnames,
            extrasaction="ignore"
        )

        writer.writeheader()

        for idx, row in enumerate(rows, start=1):
            output_row = dict(row)
            output_row["序号"] = idx
            writer.writerow(output_row)


def save_work_records_with_summary(rows, output_path, total_time, problem_name):
    """
    保存设备作业记录表，并在文件末尾追加总完成时间。

    适用于：
    q1_work_records.csv
    q2_work_records.csv
    q3_work_records.csv
    q4_work_records.csv

    注意：
    该函数会在作业表末尾追加：
    完成问题X任务的最短时长(s)
    完成问题X任务的最短时长(HH:MM:SS)
    """

    fieldnames = [
        "序号",
        "设备编号",
        "起始时间",
        "结束时间",
        "持续工作时间(s)",
        "工序编号",
    ]

    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:

        writer = csv.DictWriter(
            f,
            fieldnames=fieldnames,
            extrasaction="ignore"
        )

        writer.writeheader()

        for idx, row in enumerate(rows, start=1):
            output_row = dict(row)
            output_row["序号"] = idx
            writer.writerow(output_row)

        # 空一行，再写总工期
        f.write("\n")

        summary_writer = csv.writer(f)
        summary_writer.writerow([f"完成{problem_name}任务的最短时长(s)", total_time])
        summary_writer.writerow([
            f"完成{problem_name}任务的最短时长(HH:MM:SS)",
            seconds_to_hms(total_time)
        ])


def save_summary(total_time, output_path, problem_name):
    """
    保存单独的总工期汇总文件。

    目前问题2已经不再使用该函数；
    但保留它，方便后续问题3、问题4需要单独汇总时使用。
    """

    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)

        writer.writerow(["问题", "指标", "数值"])
        writer.writerow([problem_name, "完成任务的最短时长(s)", total_time])
        writer.writerow([problem_name, "完成任务的最短时长(HH:MM:SS)", seconds_to_hms(total_time)])