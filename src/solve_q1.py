# src/solve_q1.py

"""
问题1求解脚本。

问题1：
由班组1独立承担A车间全部整修任务。

修正假设：
同类型设备可以并行分担同一道工序。
因此：
A1 使用 5 台精密灌装机 + 4 台自动化输送臂；
A2 使用 1 台高速抛光机 + 5 台工业清洗机；
A3 使用 1 台自动传感多功能机。

本脚本输出：
1. outputs/q1_work_records.csv
   设备作业记录表，文件末尾包含问题1总完成时间。

2. outputs/q1_move_records.csv
   设备转运记录表。

3. outputs/q1_device_timeline.csv
   设备完整状态流水表。

"""

import os

from data import (
    JOBS,
    TEAM1_DEVICE_COUNTS,
    MOVE_SPEED,
    build_symmetric_distance,
)
from utils import (
    create_devices,
    parallel_work_time,
    move_time,
    record_device_activity,
    seconds_to_hms,
    save_csv,
    save_work_records_with_summary,
)


def solve_q1(include_initial_move=True):
    """
    求解问题1。

    include_initial_move:
        True:
            计入班组1到A车间的初始运输时间。
            A1 从 00:03:20 开始。

        False:
            不计入初始运输时间。
            认为所有设备初始已经在 A 车间，A1 从 00:00:00 开始。
    """

    distance = build_symmetric_distance()
    devices = create_devices("班组1", TEAM1_DEVICE_COUNTS)

    workshop = "A"

    work_records = []
    move_records = []
    timeline_records = []

    # 如果不计初始移动，则认为所有设备初始已经在 A 车间
    if not include_initial_move:
        for device in devices:
            device["location"] = workshop

    current_time = 0

    # A车间工序：A1 -> A2 -> A3
    for process_id, process_ops in JOBS[workshop]:

        process_start = current_time
        process_plans = []

        # 先计算该工序所需各类设备的计划，不立即写入记录
        for device_type, quantity, efficiency in process_ops:

            selected_devices = [
                d for d in devices
                if d["type"] == device_type
            ]

            device_num = len(selected_devices)

            duration = parallel_work_time(
                quantity=quantity,
                efficiency=efficiency,
                device_num=device_num
            )

            latest_arrival = max(
                d["available"] + move_time(d["location"], workshop, distance, MOVE_SPEED)
                for d in selected_devices
            )

            process_start = max(process_start, latest_arrival)

            process_plans.append({
                "device_type": device_type,
                "selected_devices": selected_devices,
                "duration": duration,
            })

        # 该工序的完成时间取各类设备完成时间的最大值
        process_finish = max(
            process_start + plan["duration"]
            for plan in process_plans
        )

        # 统一按照 process_start 记录所有参与设备
        for plan in process_plans:

            device_type = plan["device_type"]
            duration = plan["duration"]
            selected_devices = plan["selected_devices"]

            for device in selected_devices:

                record_device_activity(
                    device=device,
                    workshop=workshop,
                    device_type=device_type,
                    process_id=process_id,
                    process_start=process_start,
                    duration=duration,
                    distance=distance,
                    speed=MOVE_SPEED,
                    work_records=work_records,
                    move_records=move_records,
                    timeline_records=timeline_records
                )

        # 下一道工序必须等待当前工序全部完成
        current_time = process_finish

    # 排序
    work_records = sorted(
        work_records,
        key=lambda row: (
            row["起始时间_s"],
            row["结束时间_s"],
            row["设备编号"]
        )
    )

    move_records = sorted(
        move_records,
        key=lambda row: (
            row["出发时间_s"],
            row["到达时间_s"],
            row["设备编号"]
        )
    )

    timeline_records = sorted(
        timeline_records,
        key=lambda row: (
            row["设备编号"],
            row["开始时间_s"],
            row["结束时间_s"],
            row["状态"]
        )
    )

    total_time = max(row["结束时间_s"] for row in work_records)

    return work_records, move_records, timeline_records, total_time


def remove_stale_summary_file():
    """
    删除旧版本生成的 q1_summary.csv。

    新版本已经将总工期合并到 q1_work_records.csv 末尾，
    因此不再需要单独的 q1_summary.csv。
    """

    stale_path = "outputs/q1_summary.csv"

    if os.path.exists(stale_path):
        os.remove(stale_path)


def main():
    work_records, move_records, timeline_records, total_time = solve_q1(
        include_initial_move=True
    )

    # 表1：设备作业记录表，末尾追加总完成时间
    save_work_records_with_summary(
        rows=work_records,
        output_path="outputs/q1_work_records.csv",
        total_time=total_time,
        problem_name="问题1"
    )

    # 辅助表A：设备转运记录表
    save_csv(
        rows=move_records,
        output_path="outputs/q1_move_records.csv",
        fieldnames=[
            "序号",
            "设备编号",
            "出发位置",
            "到达位置",
            "出发时间",
            "到达时间",
            "转运耗时(s)",
            "对应工序",
        ]
    )

    # 辅助表B：设备完整状态流水表
    save_csv(
        rows=timeline_records,
        output_path="outputs/q1_device_timeline.csv",
        fieldnames=[
            "序号",
            "设备编号",
            "状态",
            "位置/路径",
            "开始时间",
            "结束时间",
            "持续时间(s)",
            "关联工序",
        ]
    )

    # 删除旧版遗留的 q1_summary.csv
    remove_stale_summary_file()

    print("问题1求解完成。")
    print("完成问题1任务的总时长：", total_time, "s")
    print("完成问题1任务的总时长：", seconds_to_hms(total_time))

    print("\n已输出文件：")
    print("1. outputs/q1_work_records.csv  作业记录表，末尾包含总完成时间")
    print("2. outputs/q1_move_records.csv")
    print("3. outputs/q1_device_timeline.csv")

    print("\n前20条作业记录：")
    for idx, row in enumerate(work_records[:20], start=1):
        print(
            idx,
            row["设备编号"],
            row["起始时间"],
            row["结束时间"],
            row["持续工作时间(s)"],
            row["工序编号"]
        )

    print("\n前20条转运记录：")
    for idx, row in enumerate(move_records[:20], start=1):
        print(
            idx,
            row["设备编号"],
            row["出发位置"],
            row["到达位置"],
            row["出发时间"],
            row["到达时间"],
            row["转运耗时(s)"],
            row["对应工序"]
        )


if __name__ == "__main__":
    main()