# src/solve_q2.py

"""
问题2求解脚本：多策略启发式 + 瓶颈设备局部搜索版本。

问题2：
仅使用班组1设备，完成 A、B、C、D、E 五个车间任务。

修正假设：
1. 同一道工序允许不同类设备共同完成；
2. 当同类型设备有多台时，允许它们同时作业并分担同一道工序的工程量；
3. 同一台设备同一时刻只能服务一道工序；
4. 同一车间内工序顺序固定；
5. 同一台设备在同一车间不同工序之间使用时，运输时间忽略；
6. 同一台设备在不同车间之间转移时，跨车间运输时间不可忽略。

输出：
1. outputs/q2_work_records.csv
2. outputs/q2_move_records.csv
3. outputs/q2_device_timeline.csv
4. outputs/q2_strategy_compare.csv
"""

import random
from itertools import product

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
from beam_search_scheduler import schedule_beam, schedule_sequence_local_search


# ============================================================
# 一、全局参数
# ============================================================

BOTTLENECK_DEVICE_TYPES = {
    "高速抛光机",
    "自动传感多功能机",
}

RANDOM_SEARCH_TIMES = 120
LOCAL_SEARCH_MAX_ITER = 30


# ============================================================
# 二、策略排序优先级
# ============================================================

def strategy_priority(strategy):
    """
    当多个策略完成时间相同时，用该函数决定显示顺序。

    注意：
    earliest_finish 是当前问题2的基准最优策略。
    如果 bottleneck_local_search 没有真正改进，它应排在 earliest_finish 后面。
    """

    priority = {
        "bottleneck_local_search": 0,
        "sequence_local_search": 1,
        "beam_search": 2,
        "bottleneck_local_search_no_improve": 3,
        "earliest_finish": 4,
        "critical_path": 5,
        "bottleneck_tail": 6,
        "random_hybrid": 7,
        "bottleneck_first": 8,
        "d_priority": 9,
        "longest_duration": 10,
        "hybrid": 11,
        "bottleneck_order_guided": 12,
    }

    return priority.get(strategy, 99)


# ============================================================
# 三、关键路径与工序特征估计
# ============================================================

def operation_min_duration(process_ops, device_counts):
    """
    估计某一道工序在理想情况下的最短持续时间。

    理想情况：
    该工序需要的每一种设备类型，都投入班组1中该类型的全部设备。

    该函数仅用于启发式评分，不代表实际工序持续时间。
    """

    durations = []

    for device_type, quantity, efficiency in process_ops:
        max_device_num = device_counts[device_type]

        duration = parallel_work_time(
            quantity=quantity,
            efficiency=efficiency,
            device_num=max_device_num
        )

        durations.append(duration)

    return max(durations)


def operation_uses_bottleneck(process_ops):
    """
    判断工序是否使用瓶颈设备。
    """

    for device_type, _, _ in process_ops:
        if device_type in BOTTLENECK_DEVICE_TYPES:
            return True

    return False


def remaining_tail_lower_bound(workshop, next_index, device_counts):
    """
    估计某车间从 next_index 之后剩余工序的最短时间下界。
    """

    remain = 0
    process_list = JOBS[workshop]

    for i in range(next_index, len(process_list)):
        _, process_ops = process_list[i]
        remain += operation_min_duration(process_ops, device_counts)

    return remain


def remaining_bottleneck_lower_bound(workshop, next_index, device_counts):
    """
    估计某车间从 next_index 之后涉及瓶颈设备的剩余工序时间下界。
    """

    remain = 0
    process_list = JOBS[workshop]

    for i in range(next_index, len(process_list)):
        _, process_ops = process_list[i]

        if operation_uses_bottleneck(process_ops):
            remain += operation_min_duration(process_ops, device_counts)

    return remain


# ============================================================
# 四、为某一道工序选择并行设备组合
# ============================================================

def best_parallel_allocation(process_ops, workshop, devices, job_ready_time, distance):
    """
    为某一道工序选择较优的并行设备组合。

    对该工序需要的每一种设备类型，枚举投入 1 台、2 台、...、全部同类设备；
    如果工序需要多种设备，则对各类设备投入数量做笛卡尔积枚举；
    选择使该工序完成时间最早的设备组合。
    """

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
        else:
            if candidate_plan["finish_time"] < best_plan["finish_time"]:
                best_plan = candidate_plan
            elif (
                candidate_plan["finish_time"] == best_plan["finish_time"]
                and candidate_plan["used_device_num"] < best_plan["used_device_num"]
            ):
                best_plan = candidate_plan

    return best_plan


# ============================================================
# 五、瓶颈设备序列工具函数
# ============================================================

def extract_bottleneck_sequences(work_records):
    """
    从当前调度结果中提取瓶颈设备上的工序顺序。

    返回示例：
    {
        "高速抛光机": ["C4-1", "B4", "A2", ...],
        "自动传感多功能机": ["E3", "B4", "C5-1", ...]
    }
    """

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
    """
    对瓶颈设备序列做相邻交换，生成邻域解。
    """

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
    """
    返回某工序在瓶颈设备序列中的最小排名。

    排名越小，优先级越高。
    如果该工序不涉及瓶颈设备，则返回一个很大的数。
    """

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
# 六、候选工序评分规则
# ============================================================

def candidate_key(candidate, strategy_name, rng, bottleneck_sequences=None):
    """
    根据不同策略，返回候选工序排序键。

    排序键越小，优先级越高。
    """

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
# 七、单次调度
# ============================================================

def schedule_once(strategy_name, random_seed=0, bottleneck_sequences=None):
    """
    按指定策略运行一次完整调度。
    """

    rng = random.Random(random_seed)

    distance = build_symmetric_distance()
    devices = create_devices("班组1", TEAM1_DEVICE_COUNTS)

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
                next_index=job_index[workshop] + 1,
                device_counts=TEAM1_DEVICE_COUNTS
            )

            bottleneck_tail_lb = remaining_bottleneck_lower_bound(
                workshop=workshop,
                next_index=job_index[workshop] + 1,
                device_counts=TEAM1_DEVICE_COUNTS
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
# 八、瓶颈设备局部搜索
# ============================================================

def bottleneck_local_search(initial_result, max_iter=LOCAL_SEARCH_MAX_ITER):
    """
    基于当前最好结果，对瓶颈设备作业序列做局部搜索。

    若局部搜索没有改进，则返回与 initial_result 相同总工期的结果。
    """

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
# 九、多策略搜索
# ============================================================

def solve_q2_multi_strategy():
    """
    多策略求解问题2。
    """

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
        create_devices_func=lambda: create_devices("\u73ed\u7ec41", TEAM1_DEVICE_COUNTS),
        device_counts=TEAM1_DEVICE_COUNTS,
        beam_width=240,
    )
    results.append(beam_result)

    sequence_result = schedule_sequence_local_search(
        create_devices_func=lambda: create_devices("\u73ed\u7ec41", TEAM1_DEVICE_COUNTS),
        initial_result=beam_result,
        max_iterations=12000,
        random_seed=7,
        initial_temperature=5000,
        final_temperature=100,
    )
    results.append(sequence_result)

    # 第一次排序：找到当前最优基础解
    results = sorted(
        results,
        key=lambda r: (
            r["total_time"],
            strategy_priority(r["strategy"]),
            r["seed"]
        )
    )

    initial_best = results[0]

    # 瓶颈局部搜索
    local_search_result = bottleneck_local_search(
        initial_result=initial_best,
        max_iter=LOCAL_SEARCH_MAX_ITER
    )

    # 保留局部搜索记录，但同时间时 earliest_finish 会排在它前面
    results.append(local_search_result)

    # 第二次排序：最终排序
    results = sorted(
        results,
        key=lambda r: (
            r["total_time"],
            strategy_priority(r["strategy"]),
            r["seed"]
        )
    )

    best_result = results[0]

    compare_records = []

    for r in results:
        compare_records.append({
            "策略": r["strategy"],
            "随机种子": r["seed"],
            "完成时间(s)": r["total_time"],
            "完成时间(HH:MM:SS)": seconds_to_hms(r["total_time"]),
            "作业记录数": len(r["work_records"]),
            "转运记录数": len(r["move_records"]),
            "状态流水记录数": len(r["timeline_records"]),
        })

    return best_result, compare_records


# ============================================================
# 十、程序入口
# ============================================================

def main():
    best_result, compare_records = solve_q2_multi_strategy()

    work_records = best_result["work_records"]
    move_records = best_result["move_records"]
    timeline_records = best_result["timeline_records"]
    total_time = best_result["total_time"]
    best_strategy = best_result["strategy"]
    best_seed = best_result["seed"]

    save_work_records_with_summary(
        rows=work_records,
        output_path="outputs/q2_work_records.csv",
        total_time=total_time,
        problem_name="问题2"
    )

    save_csv(
        rows=move_records,
        output_path="outputs/q2_move_records.csv",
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
        output_path="outputs/q2_device_timeline.csv",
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
        rows=compare_records,
        output_path="outputs/q2_strategy_compare.csv",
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

    print("问题2多策略 + 瓶颈局部搜索求解完成。")
    print("最优策略：", best_strategy)
    print("随机种子 / 局部搜索接受次数：", best_seed)
    print("完成问题2任务的总时长：", total_time, "s")
    print("完成问题2任务的总时长：", seconds_to_hms(total_time))

    print("\n已输出文件：")
    print("1. outputs/q2_work_records.csv  作业记录表，末尾包含总完成时间")
    print("2. outputs/q2_move_records.csv")
    print("3. outputs/q2_device_timeline.csv")
    print("4. outputs/q2_strategy_compare.csv")

    print("\n策略对比前10名：")
    for idx, row in enumerate(compare_records[:10], start=1):
        print(
            idx,
            row["策略"],
            row["随机种子"],
            row["完成时间(s)"],
            row["完成时间(HH:MM:SS)"]
        )

    print("\n前20条最优作业记录：")
    for idx, row in enumerate(work_records[:20], start=1):
        print(
            idx,
            row["设备编号"],
            row["起始时间"],
            row["结束时间"],
            row["持续工作时间(s)"],
            row["工序编号"]
        )


if __name__ == "__main__":
    main()
