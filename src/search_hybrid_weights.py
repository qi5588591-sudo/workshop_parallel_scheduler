# src/search_hybrid_weights.py

"""
hybrid / random_hybrid 权重网格搜索脚本。

用途：
1. 对问题2、问题3、问题4中的 hybrid / random_hybrid 策略进行参数寻优；
2. 检查经验设定的权重是否还能继续降低总完成时间；
3. 输出 q2_weight_search.csv、q3_weight_search.csv、q4_weight_search.csv。

运行命令：
python src/search_hybrid_weights.py

注意：
该脚本不会修改 solve_q2.py、solve_q3.py、solve_q4.py。
它只是临时替换 candidate_key 函数来测试不同权重组合。
"""

import itertools

import solve_q2 as q2
import solve_q3 as q3
import solve_q4 as q4

from utils import seconds_to_hms, save_csv


# ============================================================
# 一、网格搜索参数
# ============================================================

# 车间剩余工序时间权重
TAIL_WEIGHTS = [0.3, 0.5, 0.7]

# 剩余瓶颈工序时间权重
BOTTLENECK_TAIL_WEIGHTS = [0.2, 0.4, 0.6]

# 当前工序涉及瓶颈设备时的奖励
BOTTLENECK_BONUSES = [3000, 6000, 9000]

# D车间优先奖励
D_BONUSES = [0, 3000, 5000]

# random_hybrid 中随机扰动幅度
NOISE_RANGES = [3000, 6000, 9000]

# random_hybrid 每组权重测试的随机种子
RANDOM_SEEDS = [0, 1, 2]

# 问题4当前最优购置方案
Q4_BEST_PURCHASE_PLAN = {
    "自动化输送臂": 0,
    "工业清洗机": 0,
    "精密灌装机": 1,
    "自动传感多功能机": 3,
    "高速抛光机": 3,
}

Q4_BEST_DEPLOYMENT_MODE = "all_team1"


# ============================================================
# 二、构造权重组合
# ============================================================

def generate_hybrid_weight_grid():
    """
    生成 hybrid 策略的权重组合。
    """

    grid = []

    for tail_w, btail_w, bbonus, dbonus in itertools.product(
        TAIL_WEIGHTS,
        BOTTLENECK_TAIL_WEIGHTS,
        BOTTLENECK_BONUSES,
        D_BONUSES
    ):
        grid.append({
            "tail_w": tail_w,
            "bottleneck_tail_w": btail_w,
            "bottleneck_bonus": bbonus,
            "d_bonus": dbonus,
            "noise_range": 0,
        })

    return grid


def generate_random_hybrid_weight_grid():
    """
    生成 random_hybrid 策略的权重组合。
    """

    grid = []

    for tail_w, btail_w, bbonus, dbonus, noise_range in itertools.product(
        TAIL_WEIGHTS,
        BOTTLENECK_TAIL_WEIGHTS,
        BOTTLENECK_BONUSES,
        D_BONUSES,
        NOISE_RANGES
    ):
        grid.append({
            "tail_w": tail_w,
            "bottleneck_tail_w": btail_w,
            "bottleneck_bonus": bbonus,
            "d_bonus": dbonus,
            "noise_range": noise_range,
        })

    return grid


# ============================================================
# 三、临时替换 candidate_key
# ============================================================

def build_tuned_candidate_key(original_candidate_key, params):
    """
    构造带参数的 candidate_key 函数。

    只拦截：
    1. hybrid_grid
    2. random_hybrid_grid

    其他策略仍然调用原始 candidate_key。
    """

    def tuned_candidate_key(candidate, strategy_name, rng, bottleneck_sequences=None):

        if strategy_name not in {
            "hybrid_grid",
            "random_hybrid_grid",
        }:
            return original_candidate_key(
                candidate,
                strategy_name,
                rng,
                bottleneck_sequences=bottleneck_sequences
            )

        plan = candidate["plan"]

        workshop = candidate["workshop"]

        start_time = plan["start_time"]
        finish_time = plan["finish_time"]

        tail_lb = candidate["tail_lb"]
        bottleneck_tail_lb = candidate["bottleneck_tail_lb"]
        uses_bottleneck = candidate["uses_bottleneck"]

        score = (
            finish_time
            + params["tail_w"] * tail_lb
            + params["bottleneck_tail_w"] * bottleneck_tail_lb
            - (params["bottleneck_bonus"] if uses_bottleneck else 0)
            - (params["d_bonus"] if workshop == "D" else 0)
        )

        if strategy_name == "random_hybrid_grid":
            noise_range = params["noise_range"]
            score += rng.uniform(-noise_range, noise_range)

        return (
            score,
            finish_time,
            start_time,
            rng.random(),
        )

    return tuned_candidate_key


# ============================================================
# 四、问题2权重搜索
# ============================================================

def search_q2_weights():
    """
    对问题2进行 hybrid / random_hybrid 权重搜索。
    """

    original_candidate_key = q2.candidate_key
    records = []

    # hybrid_grid
    for idx, params in enumerate(generate_hybrid_weight_grid(), start=1):

        q2.candidate_key = build_tuned_candidate_key(
            original_candidate_key,
            params
        )

        result = q2.schedule_once(
            strategy_name="hybrid_grid",
            random_seed=0
        )

        records.append({
            "问题": "问题2",
            "策略": "hybrid_grid",
            "参数编号": idx,
            "随机种子": 0,
            "tail_w": params["tail_w"],
            "bottleneck_tail_w": params["bottleneck_tail_w"],
            "bottleneck_bonus": params["bottleneck_bonus"],
            "d_bonus": params["d_bonus"],
            "noise_range": params["noise_range"],
            "完成时间(s)": result["total_time"],
            "完成时间(HH:MM:SS)": seconds_to_hms(result["total_time"]),
        })

    # random_hybrid_grid
    param_id = 0

    for params in generate_random_hybrid_weight_grid():

        param_id += 1

        for seed in RANDOM_SEEDS:

            q2.candidate_key = build_tuned_candidate_key(
                original_candidate_key,
                params
            )

            result = q2.schedule_once(
                strategy_name="random_hybrid_grid",
                random_seed=seed
            )

            records.append({
                "问题": "问题2",
                "策略": "random_hybrid_grid",
                "参数编号": param_id,
                "随机种子": seed,
                "tail_w": params["tail_w"],
                "bottleneck_tail_w": params["bottleneck_tail_w"],
                "bottleneck_bonus": params["bottleneck_bonus"],
                "d_bonus": params["d_bonus"],
                "noise_range": params["noise_range"],
                "完成时间(s)": result["total_time"],
                "完成时间(HH:MM:SS)": seconds_to_hms(result["total_time"]),
            })

    q2.candidate_key = original_candidate_key

    records = sorted(
        records,
        key=lambda r: (
            r["完成时间(s)"],
            r["策略"],
            r["参数编号"],
            r["随机种子"]
        )
    )

    return records


# ============================================================
# 五、问题3权重搜索
# ============================================================

def search_q3_weights():
    """
    对问题3进行 hybrid / random_hybrid 权重搜索。
    """

    original_candidate_key = q3.candidate_key
    records = []

    # hybrid_grid
    for idx, params in enumerate(generate_hybrid_weight_grid(), start=1):

        q3.candidate_key = build_tuned_candidate_key(
            original_candidate_key,
            params
        )

        result = q3.schedule_once(
            strategy_name="hybrid_grid",
            random_seed=0
        )

        records.append({
            "问题": "问题3",
            "策略": "hybrid_grid",
            "参数编号": idx,
            "随机种子": 0,
            "tail_w": params["tail_w"],
            "bottleneck_tail_w": params["bottleneck_tail_w"],
            "bottleneck_bonus": params["bottleneck_bonus"],
            "d_bonus": params["d_bonus"],
            "noise_range": params["noise_range"],
            "完成时间(s)": result["total_time"],
            "完成时间(HH:MM:SS)": seconds_to_hms(result["total_time"]),
        })

    # random_hybrid_grid
    param_id = 0

    for params in generate_random_hybrid_weight_grid():

        param_id += 1

        for seed in RANDOM_SEEDS:

            q3.candidate_key = build_tuned_candidate_key(
                original_candidate_key,
                params
            )

            result = q3.schedule_once(
                strategy_name="random_hybrid_grid",
                random_seed=seed
            )

            records.append({
                "问题": "问题3",
                "策略": "random_hybrid_grid",
                "参数编号": param_id,
                "随机种子": seed,
                "tail_w": params["tail_w"],
                "bottleneck_tail_w": params["bottleneck_tail_w"],
                "bottleneck_bonus": params["bottleneck_bonus"],
                "d_bonus": params["d_bonus"],
                "noise_range": params["noise_range"],
                "完成时间(s)": result["total_time"],
                "完成时间(HH:MM:SS)": seconds_to_hms(result["total_time"]),
            })

    q3.candidate_key = original_candidate_key

    records = sorted(
        records,
        key=lambda r: (
            r["完成时间(s)"],
            r["策略"],
            r["参数编号"],
            r["随机种子"]
        )
    )

    return records


# ============================================================
# 六、问题4权重搜索
# ============================================================

def search_q4_weights():
    """
    对问题4当前最优购置方案进行 hybrid / random_hybrid 权重搜索。

    注意：
    这里不是重新枚举购置方案，而是在当前最优购置方案下优化调度权重。

    当前最优购置方案：
    精密灌装机×1；自动传感多功能机×3；高速抛光机×3
    """

    original_candidate_key = q4.candidate_key
    records = []

    purchase_plan = Q4_BEST_PURCHASE_PLAN
    deployment_mode = Q4_BEST_DEPLOYMENT_MODE
    device_counts = q4.add_purchase_counts(
        q4.BASE_DEVICE_COUNTS,
        purchase_plan
    )

    # hybrid_grid
    for idx, params in enumerate(generate_hybrid_weight_grid(), start=1):

        q4.candidate_key = build_tuned_candidate_key(
            original_candidate_key,
            params
        )

        result = q4.schedule_once(
            strategy_name="hybrid_grid",
            purchase_plan=purchase_plan,
            deployment_mode=deployment_mode,
            device_counts=device_counts,
            random_seed=0
        )

        records.append({
            "问题": "问题4",
            "策略": "hybrid_grid",
            "参数编号": idx,
            "随机种子": 0,
            "购置方案": q4.purchase_plan_to_string(purchase_plan),
            "部署方式": deployment_mode,
            "购置费用": q4.calculate_purchase_cost(purchase_plan),
            "tail_w": params["tail_w"],
            "bottleneck_tail_w": params["bottleneck_tail_w"],
            "bottleneck_bonus": params["bottleneck_bonus"],
            "d_bonus": params["d_bonus"],
            "noise_range": params["noise_range"],
            "完成时间(s)": result["total_time"],
            "完成时间(HH:MM:SS)": seconds_to_hms(result["total_time"]),
        })

    # random_hybrid_grid
    param_id = 0

    for params in generate_random_hybrid_weight_grid():

        param_id += 1

        for seed in RANDOM_SEEDS:

            q4.candidate_key = build_tuned_candidate_key(
                original_candidate_key,
                params
            )

            result = q4.schedule_once(
                strategy_name="random_hybrid_grid",
                purchase_plan=purchase_plan,
                deployment_mode=deployment_mode,
                device_counts=device_counts,
                random_seed=seed
            )

            records.append({
                "问题": "问题4",
                "策略": "random_hybrid_grid",
                "参数编号": param_id,
                "随机种子": seed,
                "购置方案": q4.purchase_plan_to_string(purchase_plan),
                "部署方式": deployment_mode,
                "购置费用": q4.calculate_purchase_cost(purchase_plan),
                "tail_w": params["tail_w"],
                "bottleneck_tail_w": params["bottleneck_tail_w"],
                "bottleneck_bonus": params["bottleneck_bonus"],
                "d_bonus": params["d_bonus"],
                "noise_range": params["noise_range"],
                "完成时间(s)": result["total_time"],
                "完成时间(HH:MM:SS)": seconds_to_hms(result["total_time"]),
            })

    q4.candidate_key = original_candidate_key

    records = sorted(
        records,
        key=lambda r: (
            r["完成时间(s)"],
            r["策略"],
            r["参数编号"],
            r["随机种子"]
        )
    )

    return records


# ============================================================
# 七、保存结果
# ============================================================

def save_weight_search_records(records, output_path):
    """
    保存权重搜索结果。
    """

    fieldnames = [
        "序号",
        "问题",
        "策略",
        "参数编号",
        "随机种子",
        "购置方案",
        "部署方式",
        "购置费用",
        "tail_w",
        "bottleneck_tail_w",
        "bottleneck_bonus",
        "d_bonus",
        "noise_range",
        "完成时间(s)",
        "完成时间(HH:MM:SS)",
    ]

    save_csv(
        rows=records,
        output_path=output_path,
        fieldnames=fieldnames
    )


# ============================================================
# 八、主函数
# ============================================================

def main():

    print("开始进行 hybrid / random_hybrid 权重网格搜索。")
    print("该过程可能需要几分钟，请等待。\n")

    print("正在搜索问题2权重...")
    q2_records = search_q2_weights()
    save_weight_search_records(
        q2_records,
        "outputs/q2_weight_search.csv"
    )

    print("问题2权重搜索完成。")
    print(
        "问题2最优：",
        q2_records[0]["策略"],
        "参数编号",
        q2_records[0]["参数编号"],
        "seed",
        q2_records[0]["随机种子"],
        q2_records[0]["完成时间(s)"],
        q2_records[0]["完成时间(HH:MM:SS)"]
    )

    print("\n正在搜索问题3权重...")
    q3_records = search_q3_weights()
    save_weight_search_records(
        q3_records,
        "outputs/q3_weight_search.csv"
    )

    print("问题3权重搜索完成。")
    print(
        "问题3最优：",
        q3_records[0]["策略"],
        "参数编号",
        q3_records[0]["参数编号"],
        "seed",
        q3_records[0]["随机种子"],
        q3_records[0]["完成时间(s)"],
        q3_records[0]["完成时间(HH:MM:SS)"]
    )

    print("\n正在搜索问题4权重...")
    q4_records = search_q4_weights()
    save_weight_search_records(
        q4_records,
        "outputs/q4_weight_search.csv"
    )

    print("问题4权重搜索完成。")
    print(
        "问题4最优：",
        q4_records[0]["策略"],
        "参数编号",
        q4_records[0]["参数编号"],
        "seed",
        q4_records[0]["随机种子"],
        q4_records[0]["完成时间(s)"],
        q4_records[0]["完成时间(HH:MM:SS)"]
    )

    print("\n已输出文件：")
    print("1. outputs/q2_weight_search.csv")
    print("2. outputs/q3_weight_search.csv")
    print("3. outputs/q4_weight_search.csv")

    print("\n说明：")
    print("该脚本只用于搜索 hybrid / random_hybrid 的权重组合。")
    print("如果搜索结果优于当前 q2/q3/q4 最优结果，再将对应权重写回正式求解脚本。")


if __name__ == "__main__":
    main()