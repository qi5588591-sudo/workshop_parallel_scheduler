# src/check_feasibility.py

"""
四个问题调度结果可行性检查脚本。

检查范围：
1. 问题1：q1，只检查 A 车间；
2. 问题2：q2，检查 A、B、C、D、E 五个车间；
3. 问题3：q3，检查 A、B、C、D、E 五个车间；
4. 问题4：q4，检查 A、B、C、D、E 五个车间，并检查预算约束。

检查内容：
1. 作业记录时间是否合法；
2. 同一设备作业区间是否重叠；
3. 同一设备完整时间线是否重叠；
4. 同一车间内部工序顺序是否被违反；
5. 同一工序的多设备并行作业是否同一时刻开始；
6. 转运记录时间是否自洽；
7. 问题4购置费用是否超过预算。

运行命令：
python src/check_feasibility.py
"""

import csv
import os
import re

from data import JOBS


# ============================================================
# 一、预算与设备价格
# ============================================================

BUDGET_LIMIT = 500000

DEVICE_PRICES = {
    "自动化输送臂": 50000,
    "工业清洗机": 40000,
    "精密灌装机": 35000,
    "自动传感多功能机": 80000,
    "高速抛光机": 75000,
}


# ============================================================
# 二、基础工具函数
# ============================================================

def read_csv_smart(path):
    """
    自动尝试常见编码读取 CSV。
    """

    encodings = [
        "utf-8-sig",
        "utf-8",
        "gbk",
    ]

    last_error = None

    for enc in encodings:
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                reader = csv.DictReader(f)
                return list(reader)
        except Exception as e:
            last_error = e

    raise RuntimeError(f"无法读取文件：{path}，最后错误：{last_error}")


def cell(row, col):
    """
    安全读取单元格。
    None、空值都统一转为空字符串。
    """

    value = row.get(col, "")

    if value is None:
        return ""

    return str(value).strip()


def hms_to_seconds(value):
    """
    将 HH:MM:SS 转换为秒。
    如果本身已经是数字字符串，则直接转整数。
    """

    if value is None:
        return None

    value = str(value).strip()

    if value == "":
        return None

    if re.fullmatch(r"-?\d+", value):
        return int(value)

    parts = value.split(":")

    if len(parts) != 3:
        return None

    h, m, s = parts

    try:
        return int(h) * 3600 + int(m) * 60 + int(s)
    except ValueError:
        return None


def get_time(row, second_col, hms_col):
    """
    优先读取 *_s 秒字段。
    如果不存在，则读取 HH:MM:SS 字段。
    """

    second_value = cell(row, second_col)

    if second_value != "":
        if re.fullmatch(r"-?\d+", second_value):
            return int(second_value)

    hms_value = cell(row, hms_col)

    if hms_value != "":
        return hms_to_seconds(hms_value)

    return None


def get_int(row, col):
    """
    安全读取整数列。
    """

    value = cell(row, col)

    if re.fullmatch(r"-?\d+", value):
        return int(value)

    return None


def is_process_id(value):
    """
    判断是否为工序编号。

    支持：
    A1
    A2
    B3
    D4-1
    C5-3
    """

    value = str(value).strip()

    return re.fullmatch(r"[A-E]\d+(-\d+)?", value) is not None


def is_valid_work_row(row):
    """
    判断是否为真正的作业记录。

    过滤：
    1. 总时长汇总行；
    2. 空行；
    3. 由 save_work_records_with_summary 追加的汇总信息；
    4. 工序编号不是 A1、D4-1 这类格式的行。
    """

    device_id = cell(row, "设备编号")
    process_id = cell(row, "工序编号")

    if device_id == "" or process_id == "":
        return False

    if "总" in device_id or "总" in process_id:
        return False

    if "问题" in device_id or "问题" in process_id:
        return False

    if not is_process_id(process_id):
        return False

    return True


def is_valid_timeline_row(row):
    """
    判断是否为真正的设备时间线记录。
    """

    device_id = cell(row, "设备编号")
    status = cell(row, "状态")

    if device_id == "" or status == "":
        return False

    if "总" in device_id or "总" in status:
        return False

    if "问题" in device_id or "问题" in status:
        return False

    return True


def is_valid_move_row(row):
    """
    判断是否为真正的转运记录。
    """

    device_id = cell(row, "设备编号")

    if device_id == "":
        return False

    if "总" in device_id:
        return False

    if "问题" in device_id:
        return False

    return True


def add_error(errors, problem_name, check_name, message):
    errors.append({
        "问题": problem_name,
        "检查项": check_name,
        "错误信息": message,
    })


# ============================================================
# 三、作业记录检查
# ============================================================

def check_work_time_validity(problem_name, work_rows):
    """
    检查每条作业记录：
    1. 起止时间存在；
    2. 结束时间大于起始时间；
    3. 持续时间字段与起止时间一致。
    """

    errors = []

    for row in work_rows:
        if not is_valid_work_row(row):
            continue

        device_id = cell(row, "设备编号")
        process_id = cell(row, "工序编号")

        start = get_time(row, "起始时间_s", "起始时间")
        end = get_time(row, "结束时间_s", "结束时间")
        duration = get_int(row, "持续时间(s)")

        if start is None or end is None:
            add_error(
                errors,
                problem_name,
                "作业时间合法性",
                f"{device_id} - {process_id} 缺少起止时间"
            )
            continue

        if end <= start:
            add_error(
                errors,
                problem_name,
                "作业时间合法性",
                f"{device_id} - {process_id} 结束时间不大于开始时间：{start} -> {end}"
            )

        if duration is not None:
            if end - start != duration:
                add_error(
                    errors,
                    problem_name,
                    "作业持续时间一致性",
                    f"{device_id} - {process_id} 持续时间不一致：end-start={end-start}, 记录={duration}"
                )

    return errors


def check_device_work_overlap(problem_name, work_rows):
    """
    检查同一设备是否存在作业时间重叠。
    """

    errors = []
    by_device = {}

    for row in work_rows:
        if not is_valid_work_row(row):
            continue

        device_id = cell(row, "设备编号")
        process_id = cell(row, "工序编号")

        start = get_time(row, "起始时间_s", "起始时间")
        end = get_time(row, "结束时间_s", "结束时间")

        if start is None or end is None:
            continue

        by_device.setdefault(device_id, []).append({
            "process_id": process_id,
            "start": start,
            "end": end,
        })

    for device_id, intervals in by_device.items():
        intervals = sorted(
            intervals,
            key=lambda x: (
                x["start"],
                x["end"],
                x["process_id"]
            )
        )

        for i in range(1, len(intervals)):
            prev = intervals[i - 1]
            curr = intervals[i]

            if curr["start"] < prev["end"]:
                add_error(
                    errors,
                    problem_name,
                    "同一设备作业重叠",
                    (
                        f"{device_id} 作业重叠："
                        f"{prev['process_id']} [{prev['start']}, {prev['end']}] "
                        f"与 {curr['process_id']} [{curr['start']}, {curr['end']}]"
                    )
                )

    return errors


def check_parallel_process_start(problem_name, work_rows):
    """
    检查同一工序的多设备并行记录是否同一开始时间。

    当前模型假设：
    同一工序内，多设备类型或多台同类型设备共同参与作业时，
    它们从同一个工序开始时刻开始处理。
    """

    errors = []
    by_process = {}

    for row in work_rows:
        if not is_valid_work_row(row):
            continue

        process_id = cell(row, "工序编号")
        start = get_time(row, "起始时间_s", "起始时间")

        if start is None:
            continue

        by_process.setdefault(process_id, set()).add(start)

    for process_id, starts in by_process.items():
        if len(starts) > 1:
            add_error(
                errors,
                problem_name,
                "同一工序并行开始时间",
                f"{process_id} 存在多个开始时间：{sorted(starts)}"
            )

    return errors


# ============================================================
# 四、车间工序顺序检查
# ============================================================

def build_process_intervals(work_rows):
    """
    将多条设备作业记录聚合为工序级区间：

    工序开始 = 所有相关设备记录的最小开始时间
    工序结束 = 所有相关设备记录的最大结束时间
    """

    intervals = {}

    for row in work_rows:
        if not is_valid_work_row(row):
            continue

        process_id = cell(row, "工序编号")

        start = get_time(row, "起始时间_s", "起始时间")
        end = get_time(row, "结束时间_s", "结束时间")

        if start is None or end is None:
            continue

        if process_id not in intervals:
            intervals[process_id] = {
                "start": start,
                "end": end,
            }
        else:
            intervals[process_id]["start"] = min(
                intervals[process_id]["start"],
                start
            )
            intervals[process_id]["end"] = max(
                intervals[process_id]["end"],
                end
            )

    return intervals


def check_workshop_precedence(problem_name, work_rows, expected_workshops=None):
    """
    根据 data.py 中 JOBS 的顺序检查车间内部工序顺序。

    expected_workshops:
        None 表示检查所有车间；
        ["A"] 表示只检查 A 车间，适用于问题1。
    """

    errors = []
    intervals = build_process_intervals(work_rows)

    if expected_workshops is None:
        expected_workshops = list(JOBS.keys())

    for workshop in expected_workshops:

        if workshop not in JOBS:
            add_error(
                errors,
                problem_name,
                "车间工序顺序",
                f"data.py 中不存在车间：{workshop}"
            )
            continue

        process_list = JOBS[workshop]

        prev_process_id = None
        prev_end = None

        for process_id, _ in process_list:

            if process_id not in intervals:
                add_error(
                    errors,
                    problem_name,
                    "车间工序顺序",
                    f"{workshop} 缺少工序记录：{process_id}"
                )
                continue

            start = intervals[process_id]["start"]
            end = intervals[process_id]["end"]

            if prev_end is not None and start < prev_end:
                add_error(
                    errors,
                    problem_name,
                    "车间工序顺序",
                    (
                        f"{workshop} 顺序违反："
                        f"{prev_process_id} 结束 {prev_end}，"
                        f"但 {process_id} 开始 {start}"
                    )
                )

            prev_process_id = process_id
            prev_end = end

    return errors


# ============================================================
# 五、设备时间线检查
# ============================================================

def check_device_timeline_overlap(problem_name, timeline_rows):
    """
    检查同一设备在完整时间线中是否存在状态区间重叠。
    """

    errors = []
    by_device = {}

    for row in timeline_rows:
        if not is_valid_timeline_row(row):
            continue

        device_id = cell(row, "设备编号")
        status = cell(row, "状态")
        relation = cell(row, "关联工序")

        start = get_time(row, "开始时间_s", "开始时间")
        end = get_time(row, "结束时间_s", "结束时间")

        if start is None or end is None:
            continue

        if end < start:
            add_error(
                errors,
                problem_name,
                "设备时间线合法性",
                f"{device_id} 状态 {status} 结束时间小于开始时间：{start}->{end}"
            )

        by_device.setdefault(device_id, []).append({
            "status": status,
            "relation": relation,
            "start": start,
            "end": end,
        })

    for device_id, intervals in by_device.items():
        intervals = sorted(
            intervals,
            key=lambda x: (
                x["start"],
                x["end"],
                x["status"]
            )
        )

        for i in range(1, len(intervals)):
            prev = intervals[i - 1]
            curr = intervals[i]

            if curr["start"] < prev["end"]:
                add_error(
                    errors,
                    problem_name,
                    "同一设备时间线重叠",
                    (
                        f"{device_id} 时间线重叠："
                        f"{prev['status']}({prev['relation']}) [{prev['start']}, {prev['end']}] "
                        f"与 {curr['status']}({curr['relation']}) [{curr['start']}, {curr['end']}]"
                    )
                )

    return errors


# ============================================================
# 六、转运记录检查
# ============================================================

def check_move_time_validity(problem_name, move_rows):
    """
    检查转运记录时间是否自洽：

    到达时间 - 出发时间 = 转运耗时(s)
    """

    errors = []

    for row in move_rows:
        if not is_valid_move_row(row):
            continue

        device_id = cell(row, "设备编号")
        process_id = cell(row, "对应工序")

        depart = get_time(row, "出发时间_s", "出发时间")
        arrive = get_time(row, "到达时间_s", "到达时间")
        move_duration = get_int(row, "转运耗时(s)")

        if depart is None or arrive is None:
            continue

        if arrive < depart:
            add_error(
                errors,
                problem_name,
                "转运时间合法性",
                f"{device_id} - {process_id} 到达时间早于出发时间：{depart}->{arrive}"
            )

        if move_duration is not None:
            if arrive - depart != move_duration:
                add_error(
                    errors,
                    problem_name,
                    "转运持续时间一致性",
                    f"{device_id} - {process_id} 转运时间不一致：arrive-depart={arrive-depart}, 记录={move_duration}"
                )

    return errors


# ============================================================
# 七、问题4预算检查
# ============================================================

def calculate_plan_cost(plan_text):
    """
    解析购置方案字符串并计算费用。
    """

    plan_text = str(plan_text).strip()

    if plan_text == "" or plan_text == "不新增设备":
        return 0

    total = 0
    parts = plan_text.split("；")

    for part in parts:
        if "×" not in part:
            continue

        device_type, num_text = part.split("×")
        device_type = device_type.strip()
        num_text = num_text.strip()

        if device_type not in DEVICE_PRICES:
            raise RuntimeError(f"未知设备类型：{device_type}")

        num = int(num_text)
        total += DEVICE_PRICES[device_type] * num

    return total


def check_q4_budget(problem_name, purchase_rows):
    """
    检查 q4_purchase_compare.csv 第一名方案是否超预算。
    """

    errors = []

    if not purchase_rows:
        add_error(
            errors,
            problem_name,
            "预算约束",
            "q4_purchase_compare.csv 为空"
        )
        return errors

    first = purchase_rows[0]

    plan_text = cell(first, "购置方案")
    recorded_cost = get_int(first, "购置费用")

    try:
        calculated_cost = calculate_plan_cost(plan_text)
    except Exception as e:
        add_error(
            errors,
            problem_name,
            "预算费用解析",
            f"购置方案解析失败：{plan_text}，错误：{e}"
        )
        return errors

    if recorded_cost is not None:
        if recorded_cost != calculated_cost:
            add_error(
                errors,
                problem_name,
                "预算费用一致性",
                f"购置方案费用计算不一致：记录={recorded_cost}, 重新计算={calculated_cost}, 方案={plan_text}"
            )

    if calculated_cost > BUDGET_LIMIT:
        add_error(
            errors,
            problem_name,
            "预算约束",
            f"购置方案超预算：{calculated_cost} > {BUDGET_LIMIT}, 方案={plan_text}"
        )

    return errors


# ============================================================
# 八、单个问题完整检查
# ============================================================

def check_one_problem(problem_name, prefix, expected_workshops=None, check_budget=False):
    """
    检查 q1/q2/q3/q4。
    """

    errors = []

    work_path = f"outputs/{prefix}_work_records.csv"
    move_path = f"outputs/{prefix}_move_records.csv"
    timeline_path = f"outputs/{prefix}_device_timeline.csv"

    if not os.path.exists(work_path):
        add_error(errors, problem_name, "文件存在性", f"缺少文件：{work_path}")
        return errors

    if not os.path.exists(move_path):
        add_error(errors, problem_name, "文件存在性", f"缺少文件：{move_path}")
        return errors

    if not os.path.exists(timeline_path):
        add_error(errors, problem_name, "文件存在性", f"缺少文件：{timeline_path}")
        return errors

    work_rows = read_csv_smart(work_path)
    move_rows = read_csv_smart(move_path)
    timeline_rows = read_csv_smart(timeline_path)

    errors.extend(check_work_time_validity(problem_name, work_rows))
    errors.extend(check_device_work_overlap(problem_name, work_rows))
    errors.extend(check_parallel_process_start(problem_name, work_rows))
    errors.extend(check_workshop_precedence(problem_name, work_rows, expected_workshops))
    errors.extend(check_device_timeline_overlap(problem_name, timeline_rows))
    errors.extend(check_move_time_validity(problem_name, move_rows))

    if check_budget:
        purchase_path = "outputs/q4_purchase_compare.csv"

        if os.path.exists(purchase_path):
            purchase_rows = read_csv_smart(purchase_path)
            errors.extend(check_q4_budget(problem_name, purchase_rows))
        else:
            add_error(
                errors,
                problem_name,
                "文件存在性",
                f"缺少文件：{purchase_path}"
            )

    return errors


# ============================================================
# 九、错误输出
# ============================================================

def save_errors(errors, output_path):
    """
    保存错误详情。
    """

    output_dir = os.path.dirname(output_path)

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
        fieldnames = [
            "序号",
            "问题",
            "检查项",
            "错误信息",
        ]

        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for idx, err in enumerate(errors, start=1):
            row = dict(err)
            row["序号"] = idx
            writer.writerow(row)


# ============================================================
# 十、主函数
# ============================================================

def main():
    all_errors = []

    all_errors.extend(
        check_one_problem(
            problem_name="问题1",
            prefix="q1",
            expected_workshops=["A"],
            check_budget=False
        )
    )

    all_errors.extend(
        check_one_problem(
            problem_name="问题2",
            prefix="q2",
            expected_workshops=["A", "B", "C", "D", "E"],
            check_budget=False
        )
    )

    all_errors.extend(
        check_one_problem(
            problem_name="问题3",
            prefix="q3",
            expected_workshops=["A", "B", "C", "D", "E"],
            check_budget=False
        )
    )

    all_errors.extend(
        check_one_problem(
            problem_name="问题4",
            prefix="q4",
            expected_workshops=["A", "B", "C", "D", "E"],
            check_budget=True
        )
    )

    if not all_errors:
        print("可行性检查通过。")
        print("问题1、问题2、问题3、问题4均未发现以下错误：")
        print("1. 同一设备作业重叠")
        print("2. 同一设备时间线重叠")
        print("3. 车间内部工序顺序违反")
        print("4. 作业时间记录不一致")
        print("5. 转运时间记录不一致")
        print("6. 问题4预算超限")
        return

    print("可行性检查未通过，发现以下问题：")
    print("-" * 80)

    for idx, err in enumerate(all_errors, start=1):
        print(
            f"{idx}. [{err['问题']}] "
            f"{err['检查项']}：{err['错误信息']}"
        )

    output_path = "outputs/feasibility_errors.csv"
    save_errors(all_errors, output_path)

    print("-" * 80)
    print(f"错误详情已输出：{output_path}")


if __name__ == "__main__":
    main()