# src/solve_q3.py

"""
问题3求解脚本：双班组协同调度。

问题3：
班组1和班组2共同完成 A、B、C、D、E 五个车间的全部整修任务，
目标是在满足工序顺序、设备唯一占用、跨车间转运时间等约束下，
最小化总完成时间 Cmax。

本版本特点：
1. 保留多策略启发式调度；
2. 正式加入“参数校准后的带扰动综合优先指数策略”；
3. 该策略对应前期网格搜索得到的问题3最优参数：
   tail_w = 0.3
   bottleneck_tail_w = 0.2
   bottleneck_bonus = 9000
   d_bonus = 3000
   noise_range = 9000
   seed = 2

输出：
1. outputs/q3_work_records.csv
2. outputs/q3_move_records.csv
3. outputs/q3_device_timeline.csv
4. outputs/q3_strategy_compare.csv
"""

import random
from itertools import product

from data import (
    JOBS,
    TEAM1_DEVICE_COUNTS,
    TEAM2_DEVICE_COUNTS,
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
from beam_search_scheduler import schedule_beam, schedule_sequence_local_search


# ============================================================
# 一、问题3参数
# ============================================================

RANDOM_SEARCH_TIMES = 120
LOCAL_SEARCH_MAX_ITER = 30

BOTTLENECK_DEVICE_TYPES = {
    "高速抛光机",
    "自动传感多功能机",
}

Q3_CALIBRATED_PARAMS = {
    "tail_w": 0.3,
    "bottleneck_tail_w": 0.2,
    "bottleneck_bonus": 9000,
    "d_bonus": 3000,
    "noise_range": 9000,
    "seed": 2,
}


# ============================================================
# 二、设备数量合并
# ============================================================

def merge_device_counts(counts_a, counts_b):
    merged = {}

    for device_type, count in counts_a.items():
        merged[device_type] = merged.get(device_type, 0) + count

    for device_type, count in counts_b.items():
        merged[device_type] = merged.get(device_type, 0) + count

    return merged


Q3_DEVICE_COUNTS = merge_device_counts(
    TEAM1_DEVICE_COUNTS,
    TEAM2_DEVICE_COUNTS
)


# ============================================================
# 三、策略排序优先级
# ============================================================

def strategy_priority(strategy):
    priority = {
        "bottleneck_local_search": 0,
        "sequence_local_search": 1,
        "beam_search": 2,
        "bottleneck_local_search_no_improve": 3,
        "calibrated_random_hybrid": 4,
        "earliest_finish": 5,
        "critical_path": 6,
        "bottleneck_tail": 7,
        "random_hybrid": 8,
        "bottleneck_first": 9,
        "d_priority": 10,
        "longest_duration": 11,
        "hybrid": 12,
        "bottleneck_order_guided": 13,
    }

    return priority.get(strategy, 99)


# ============================================================
# 四、关键路径与工序特征估计
# ============================================================

def operation_min_duration(process_ops):
    durations = []

    for device_type, quantity, efficiency in process_ops:
        max_device_num = Q3_DEVICE_COUNTS[device_type]

        duration = parallel_work_time(
            quantity=quantity,
            efficiency=efficiency,
            device_num=max_device_num
        )

        durations.append(duration)

    return max(durations)


def operation_uses_bottleneck(process_ops):
    for device_type, _, _ in process_ops:
        if device_type in BOTTLENECK_DEVICE_TYPES:
            return True

    return False


def remaining_tail_lower_bound(workshop, next_index):
    remain = 0
    process_list = JOBS[workshop]

    for i in range(next_index, len(process_list)):
        _, process_ops = process_list[i]
        remain += operation_min_duration(process_ops)

    return remain


def remaining_bottleneck_lower_bound(workshop, next_index):
    remain = 0
    process_list = JOBS[workshop]

    for i in range(next_index, len(process_list)):
        _, process_ops = process_list[i]

        if operation_uses_bottleneck(process_ops):
            remain += operation_min_duration(process_ops)

    return remain


# ============================================================
# 五、设备池
# ============================================================

def create_q3_devices():
    devices = []
    devices.extend(create_devices("班组1", TEAM1_DEVICE_COUNTS))
    devices.extend(create_devices("班组2", TEAM2_DEVICE_COUNTS))
    return devices


# ============================================================
# 六、为某一道工序选择并行设备组合
# ============================================================

def best_parallel_allocation(process_ops, workshop, devices, job_ready_time, distance):
    type_options = []

    for device_type, quantity, efficiency in process_ops:

        same_type_devices = [
            d for d in devices
            if d["type"] == device_type
        ]

        if not same_type_devices:
            raise RuntimeError(f"没有可用设备类型：{device_type}")

        same_type_devices = sorted(
            same_type_devices,
            key=lambda d: (
                d["available"] + move_time(d["location"], workshop, distance, MOVE_SPEED),
                d["available"],
                d["id"]
            )
        )

        options = []

        for k in range(1, len(same_type_devices) + 1):
            selected_devices = same_type_devices[:k]

            arrival_time = max(
                d["available"] + move_time(d["location"], workshop, distance, MOVE_SPEED)
                for d in selected_devices
            )

            duration = parallel_work_time(
                quantity=quantity,
                efficiency=efficiency,
                device_num=k
            )

            options.append({
                "device_type": device_type,
                "quantity": quantity,
                "efficiency": efficiency,
                "device_num": k,
                "selected_devices": selected_devices,
                "arrival_time": arrival_time,
                "duration": duration,
            })

        type_options.append(options)

    best_plan = None

    for combo in product(*type_options):

        start_time = max(
            [job_ready_time] + [item["arrival_time"] for item in combo]
        )

        finish_time = max(
            start_time + item["duration"]
            for item in combo
        )

        used_device_num = sum(item["device_num"] for item in combo)

        candidate_plan = {
            "start_time": start_time,
            "finish_time": finish_time,
            "used_device_num": used_device_num,
            "combo": combo,
        }

        if best_plan is None:
            best_plan = candidate_plan
        elif candidate_plan["finish_time"] < best_plan["finish_time"]:
            best_plan = candidate_plan
        elif (
            candidate_plan["finish_time"] == best_plan["finish_time"]
            and candidate_plan["used_device_num"] < best_plan["used_device_num"]
        ):
            best_plan = candidate_plan

    return best_plan


# ============================================================
# 七、瓶颈设备序列工具
# ============================================================

def extract_bottleneck_sequences(work_records):
    sequences = {
        "高速抛光机": [],
        "自动传感多功能机": [],
    }

    seen = {
        "高速抛光机": set(),
        "自动传感多功能机": set(),
    }

    for row in sorted(work_records, key=lambda r: r["起始时间_s"]):
        device_type = row.get("设备类型", "")
        process_id = row["工序编号"]

        if device_type in sequences and process_id not in seen[device_type]:
            sequences[device_type].append(process_id)
            seen[device_type].add(process_id)

    return sequences


def generate_neighbor_sequences(sequences):
    neighbors = []

    for device_type, seq in sequences.items():

        for i in range(len(seq) - 1):
            new_sequences = {
                k: list(v)
                for k, v in sequences.items()
            }

            new_sequences[device_type][i], new_sequences[device_type][i + 1] = (
                new_sequences[device_type][i + 1],
                new_sequences[device_type][i],
            )

            neighbors.append(new_sequences)

    return neighbors


def get_bottleneck_order_rank(process_id, process_ops, bottleneck_sequences):
    if bottleneck_sequences is None:
        return 10_000

    ranks = []

    for device_type, _, _ in process_ops:
        if device_type in bottleneck_sequences:
            seq = bottleneck_sequences[device_type]

            if process_id in seq:
                ranks.append(seq.index(process_id))

    if not ranks:
        return 10_000

    return min(ranks)


# ============================================================
# 八、候选工序评分规则
# ============================================================

def candidate_key(candidate, strategy_name, rng, bottleneck_sequences=None):
    plan = candidate["plan"]

    workshop = candidate["workshop"]
    process_id = candidate["process_id"]
    process_ops = candidate["process_ops"]

    start_time = plan["start_time"]
    finish_time = plan["finish_time"]
    duration = finish_time - start_time

    tail_lb = candidate["tail_lb"]
    bottleneck_tail_lb = candidate["bottleneck_tail_lb"]

    uses_bottleneck = candidate["uses_bottleneck"]

    if strategy_name == "earliest_finish":
        return (
            finish_time,
            start_time,
            rng.random(),
        )

    if strategy_name == "critical_path":
        return (
            finish_time + tail_lb,
            finish_time,
            start_time,
            rng.random(),
        )

    if strategy_name == "bottleneck_first":
        return (
            0 if uses_bottleneck else 1,
            finish_time,
            -duration,
            rng.random(),
        )

    if strategy_name == "longest_duration":
        return (
            -duration,
            finish_time,
            start_time,
            rng.random(),
        )

    if strategy_name == "d_priority":
        return (
            0 if workshop == "D" else 1,
            finish_time + tail_lb,
            finish_time,
            rng.random(),
        )

    if strategy_name == "bottleneck_tail":
        return (
            finish_time + bottleneck_tail_lb,
            0 if uses_bottleneck else 1,
            finish_time,
            rng.random(),
        )

    if strategy_name == "hybrid":
        score = (
            finish_time
            + 0.65 * tail_lb
            + 0.35 * bottleneck_tail_lb
            - (6000 if uses_bottleneck else 0)
            - (5000 if workshop == "D" else 0)
        )

        return (
            score,
            finish_time,
            start_time,
            rng.random(),
        )

    if strategy_name == "random_hybrid":
        noise = rng.uniform(-9000, 9000)

        score = (
            finish_time
            + 0.55 * tail_lb
            + 0.45 * bottleneck_tail_lb
            - (6500 if uses_bottleneck else 0)
            - (5000 if workshop == "D" else 0)
            + noise
        )

        return (
            score,
            finish_time,
            start_time,
            rng.random(),
        )

    if strategy_name == "calibrated_random_hybrid":
        params = Q3_CALIBRATED_PARAMS

        noise = rng.uniform(
            -params["noise_range"],
            params["noise_range"]
        )

        score = (
            finish_time
            + params["tail_w"] * tail_lb
            + params["bottleneck_tail_w"] * bottleneck_tail_lb
            - (params["bottleneck_bonus"] if uses_bottleneck else 0)
            - (params["d_bonus"] if workshop == "D" else 0)
            + noise
        )

        return (
            score,
            finish_time,
            start_time,
            rng.random(),
        )

    if strategy_name == "bottleneck_order_guided":
        rank = get_bottleneck_order_rank(
            process_id=process_id,
            process_ops=process_ops,
            bottleneck_sequences=bottleneck_sequences
        )

        return (
            rank,
            finish_time,
            start_time,
            rng.random(),
        )

    raise ValueError(f"未知策略：{strategy_name}")


# ============================================================
# 九、单次调度
# ============================================================

def schedule_once(strategy_name, random_seed=0, bottleneck_sequences=None):
    rng = random.Random(random_seed)

    distance = build_symmetric_distance()
    devices = create_q3_devices()

    job_index = {
        workshop: 0
        for workshop in JOBS
    }

    job_ready_time = {
        workshop: 0
        for workshop in JOBS
    }

    total_process_num = sum(len(processes) for processes in JOBS.values())
    finished_process_num = 0

    work_records = []
    move_records = []
    timeline_records = []

    while finished_process_num < total_process_num:

        candidates = []

        for workshop, process_list in JOBS.items():

            if job_index[workshop] >= len(process_list):
                continue

            process_id, process_ops = process_list[job_index[workshop]]

            plan = best_parallel_allocation(
                process_ops=process_ops,
                workshop=workshop,
                devices=devices,
                job_ready_time=job_ready_time[workshop],
                distance=distance
            )

            tail_lb = remaining_tail_lower_bound(
                workshop=workshop,
                next_index=job_index[workshop] + 1
            )

            bottleneck_tail_lb = remaining_bottleneck_lower_bound(
                workshop=workshop,
                next_index=job_index[workshop] + 1
            )

            candidates.append({
                "workshop": workshop,
                "process_id": process_id,
                "process_ops": process_ops,
                "plan": plan,
                "tail_lb": tail_lb,
                "bottleneck_tail_lb": bottleneck_tail_lb,
                "uses_bottleneck": operation_uses_bottleneck(process_ops),
            })

        best_candidate = min(
            candidates,
            key=lambda c: candidate_key(
                c,
                strategy_name,
                rng,
                bottleneck_sequences=bottleneck_sequences
            )
        )

        workshop = best_candidate["workshop"]
        process_id = best_candidate["process_id"]
        plan = best_candidate["plan"]

        process_start = plan["start_time"]
        process_finish = plan["finish_time"]

        for item in plan["combo"]:
            device_type = item["device_type"]
            duration = item["duration"]
            selected_devices = item["selected_devices"]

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

        job_ready_time[workshop] = process_finish
        job_index[workshop] += 1
        finished_process_num += 1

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

    return {
        "strategy": strategy_name,
        "seed": random_seed,
        "work_records": work_records,
        "move_records": move_records,
        "timeline_records": timeline_records,
        "total_time": total_time,
    }


# ============================================================
# 十、瓶颈设备局部搜索
# ============================================================

def bottleneck_local_search(initial_result, max_iter=LOCAL_SEARCH_MAX_ITER):
    best_time = initial_result["total_time"]
    best_sequences = extract_bottleneck_sequences(initial_result["work_records"])

    best_result = {
        "strategy": "bottleneck_local_search_no_improve",
        "seed": 0,
        "work_records": initial_result["work_records"],
        "move_records": initial_result["move_records"],
        "timeline_records": initial_result["timeline_records"],
        "total_time": initial_result["total_time"],
    }

    improved = True
    iteration = 0
    accepted_count = 0

    while improved and iteration < max_iter:

        improved = False
        iteration += 1

        neighbors = generate_neighbor_sequences(best_sequences)

        for idx, seq in enumerate(neighbors):

            result = schedule_once(
                strategy_name="bottleneck_order_guided",
                random_seed=iteration * 1000 + idx,
                bottleneck_sequences=seq
            )

            if result["total_time"] < best_time:
                best_time = result["total_time"]
                best_sequences = seq

                accepted_count += 1

                best_result = {
                    "strategy": "bottleneck_local_search",
                    "seed": accepted_count,
                    "work_records": result["work_records"],
                    "move_records": result["move_records"],
                    "timeline_records": result["timeline_records"],
                    "total_time": result["total_time"],
                }

                improved = True
                break

    return best_result


# ============================================================
# 十一、问题3主求解函数
# ============================================================

def solve_q3():
    results = []

    deterministic_strategies = [
        "earliest_finish",
        "critical_path",
        "bottleneck_tail",
    ]

    for strategy_name in deterministic_strategies:
        result = schedule_once(
            strategy_name=strategy_name,
            random_seed=0
        )
        results.append(result)

    beam_result = schedule_beam(
        create_devices_func=create_q3_devices,
        device_counts=Q3_DEVICE_COUNTS,
        beam_width=240,
    )
    results.append(beam_result)

    sequence_result = schedule_sequence_local_search(
        create_devices_func=create_q3_devices,
        initial_result=beam_result,
        max_iterations=6000,
        random_seed=11,
        initial_temperature=3000,
        final_temperature=60,
    )
    results.append(sequence_result)

    calibrated_result = schedule_once(
        strategy_name="calibrated_random_hybrid",
        random_seed=Q3_CALIBRATED_PARAMS["seed"]
    )
    results.append(calibrated_result)

    results = sorted(
        results,
        key=lambda r: (
            r["total_time"],
            strategy_priority(r["strategy"]),
            r["seed"]
        )
    )

    initial_best = results[0]

    local_result = bottleneck_local_search(
        initial_result=initial_best,
        max_iter=LOCAL_SEARCH_MAX_ITER
    )

    results.append(local_result)

    results = sorted(
        results,
        key=lambda r: (
            r["total_time"],
            strategy_priority(r["strategy"]),
            r["seed"]
        )
    )

    best_result = results[0]

    strategy_compare_records = []

    for r in results:
        strategy_compare_records.append({
            "策略": r["strategy"],
            "随机种子": r["seed"],
            "完成时间(s)": r["total_time"],
            "完成时间(HH:MM:SS)": seconds_to_hms(r["total_time"]),
            "作业记录数": len(r["work_records"]),
            "转运记录数": len(r["move_records"]),
            "状态流水记录数": len(r["timeline_records"]),
        })

    return best_result, strategy_compare_records


# ============================================================
# 十二、程序入口
# ============================================================

def main():
    best_result, strategy_compare_records = solve_q3()

    work_records = best_result["work_records"]
    move_records = best_result["move_records"]
    timeline_records = best_result["timeline_records"]

    total_time = best_result["total_time"]
    best_strategy = best_result["strategy"]
    best_seed = best_result["seed"]

    save_work_records_with_summary(
        rows=work_records,
        output_path="outputs/q3_work_records.csv",
        total_time=total_time,
        problem_name="问题3"
    )

    save_csv(
        rows=move_records,
        output_path="outputs/q3_move_records.csv",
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

    save_csv(
        rows=timeline_records,
        output_path="outputs/q3_device_timeline.csv",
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

    save_csv(
        rows=strategy_compare_records,
        output_path="outputs/q3_strategy_compare.csv",
        fieldnames=[
            "序号",
            "策略",
            "随机种子",
            "完成时间(s)",
            "完成时间(HH:MM:SS)",
            "作业记录数",
            "转运记录数",
            "状态流水记录数",
        ]
    )

    print("问题3双班组协同调度完成。")
    print("最优策略：", best_strategy)
    print("随机种子 / 局部搜索接受次数：", best_seed)
    print("完成问题3任务的总时长：", total_time, "s")
    print("完成问题3任务的总时长：", seconds_to_hms(total_time))

    print("\n已输出文件：")
    print("1. outputs/q3_work_records.csv")
    print("2. outputs/q3_move_records.csv")
    print("3. outputs/q3_device_timeline.csv")
    print("4. outputs/q3_strategy_compare.csv")

    print("\n策略对比前10名：")
    for idx, row in enumerate(strategy_compare_records[:10], start=1):
        print(
            idx,
            row["策略"],
            row["随机种子"],
            row["完成时间(s)"],
            row["完成时间(HH:MM:SS)"]
        )


if __name__ == "__main__":
    main()
