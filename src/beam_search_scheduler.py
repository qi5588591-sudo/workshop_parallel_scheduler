# src/beam_search_scheduler.py

"""
Beam-search scheduler used as an additional strategy for Q2/Q3/Q4.

The existing solvers are greedy: each step keeps only one partial schedule.
Beam search keeps several promising partial schedules, which gives the
algorithm a chance to recover from an early locally attractive choice.
"""

import copy
import math
import random
from itertools import product

from data import JOBS, MOVE_SPEED, build_symmetric_distance
from utils import (
    move_time,
    parallel_work_time,
    record_device_activity,
)


def _operation_min_duration(process_ops, device_counts):
    durations = []

    for device_type, quantity, efficiency in process_ops:
        durations.append(
            parallel_work_time(
                quantity=quantity,
                efficiency=efficiency,
                device_num=device_counts[device_type],
            )
        )

    return max(durations)


def _tail_lower_bound(workshop, next_index, device_counts):
    total = 0

    for _, process_ops in JOBS[workshop][next_index:]:
        total += _operation_min_duration(process_ops, device_counts)

    return total


def _state_signature(job_index, devices):
    device_part = tuple(
        (d["id"], d["available"], d["location"])
        for d in sorted(devices, key=lambda item: item["id"])
    )
    index_part = tuple((w, job_index[w]) for w in sorted(job_index))
    return index_part, device_part


def _score_state(job_index, devices, device_counts):
    current_makespan = max(d["available"] for d in devices)
    score = current_makespan

    for workshop in JOBS:
        next_index = job_index[workshop]
        if next_index >= len(JOBS[workshop]):
            continue

        workshop_ready = 0
        for d in devices:
            if d["location"] == workshop:
                workshop_ready = max(workshop_ready, d["available"])

        tail_lb = _tail_lower_bound(workshop, next_index, device_counts)
        score = max(score, workshop_ready + tail_lb)

    idle_pressure = sum(d["available"] for d in devices)
    return score, current_makespan, idle_pressure


def _best_parallel_allocation(process_ops, workshop, devices, job_ready_time, distance):
    type_options = []

    for device_type, quantity, efficiency in process_ops:
        same_type_devices = [
            d for d in devices
            if d["type"] == device_type
        ]

        same_type_devices = sorted(
            same_type_devices,
            key=lambda d: (
                d["available"] + move_time(d["location"], workshop, distance, MOVE_SPEED),
                d["available"],
                d["id"],
            ),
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
                device_num=k,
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

    def visit_combo(index, current):
        nonlocal best_plan

        if index == len(type_options):
            start_time = max(
                [job_ready_time] + [item["arrival_time"] for item in current]
            )
            finish_time = max(start_time + item["duration"] for item in current)
            used_device_num = sum(item["device_num"] for item in current)

            candidate = {
                "start_time": start_time,
                "finish_time": finish_time,
                "used_device_num": used_device_num,
                "combo": tuple(current),
            }

            if best_plan is None:
                best_plan = candidate
            elif candidate["finish_time"] < best_plan["finish_time"]:
                best_plan = candidate
            elif (
                candidate["finish_time"] == best_plan["finish_time"]
                and candidate["used_device_num"] < best_plan["used_device_num"]
            ):
                best_plan = candidate

            return

        for option in type_options[index]:
            current.append(option)
            visit_combo(index + 1, current)
            current.pop()

    visit_combo(0, [])
    return best_plan


def _device_option_candidates(
    device_type,
    quantity,
    efficiency,
    workshop,
    devices,
    distance,
    candidate_pool_size=8,
):
    same_type_devices = [
        d for d in devices
        if d["type"] == device_type
    ]

    same_type_devices = sorted(
        same_type_devices,
        key=lambda d: (
            d["available"] + move_time(d["location"], workshop, distance, MOVE_SPEED),
            d["available"],
            d["id"],
        ),
    )

    pool = same_type_devices[:min(candidate_pool_size, len(same_type_devices))]
    options = {}

    for k in range(1, len(same_type_devices) + 1):
        selected = tuple(same_type_devices[:k])
        options[tuple(d["id"] for d in selected)] = selected

    for k in range(1, len(pool) + 1):
        selected = tuple(pool[:k])
        options[tuple(d["id"] for d in selected)] = selected

        if k < len(pool):
            base = list(pool[:max(0, k - 1)])
            for extra in pool[k:]:
                selected = tuple(base + [extra])
                selected = tuple(sorted(selected, key=lambda d: d["id"]))
                options[tuple(d["id"] for d in selected)] = selected

    result = []
    for selected_devices in options.values():
        k = len(selected_devices)
        arrival_time = max(
            d["available"] + move_time(d["location"], workshop, distance, MOVE_SPEED)
            for d in selected_devices
        )
        duration = parallel_work_time(
            quantity=quantity,
            efficiency=efficiency,
            device_num=k,
        )

        result.append({
            "device_type": device_type,
            "quantity": quantity,
            "efficiency": efficiency,
            "device_num": k,
            "selected_devices": selected_devices,
            "arrival_time": arrival_time,
            "duration": duration,
        })

    return sorted(
        result,
        key=lambda item: (
            item["arrival_time"] + item["duration"],
            item["duration"],
            item["device_num"],
            tuple(d["id"] for d in item["selected_devices"]),
        ),
    )


def _top_parallel_allocations(
    process_ops,
    workshop,
    devices,
    job_ready_time,
    distance,
    allocation_width,
):
    type_options = []

    for device_type, quantity, efficiency in process_ops:
        options = _device_option_candidates(
            device_type=device_type,
            quantity=quantity,
            efficiency=efficiency,
            workshop=workshop,
            devices=devices,
            distance=distance,
        )
        type_options.append(options[:max(allocation_width * 3, allocation_width)])

    plans = []
    for combo in product(*type_options):
        start_time = max(
            [job_ready_time] + [item["arrival_time"] for item in combo]
        )
        finish_time = max(start_time + item["duration"] for item in combo)
        used_device_num = sum(item["device_num"] for item in combo)

        plans.append({
            "start_time": start_time,
            "finish_time": finish_time,
            "used_device_num": used_device_num,
            "combo": tuple(combo),
        })

    unique = {}
    for plan in plans:
        signature = tuple(
            (
                item["device_type"],
                item["duration"],
                tuple(d["id"] for d in item["selected_devices"]),
            )
            for item in plan["combo"]
        )
        current = unique.get(signature)
        if current is None or plan["finish_time"] < current["finish_time"]:
            unique[signature] = plan

    ranked = sorted(
        unique.values(),
        key=lambda plan: (
            plan["finish_time"],
            plan["used_device_num"],
            plan["start_time"],
            tuple(
                tuple(d["id"] for d in item["selected_devices"])
                for item in plan["combo"]
            ),
        ),
    )

    selected = []
    seen_shapes = set()
    for plan in ranked:
        shape = tuple(item["device_num"] for item in plan["combo"])
        if len(selected) < allocation_width or shape not in seen_shapes:
            selected.append(plan)
            seen_shapes.add(shape)
        if len(selected) >= allocation_width:
            break

    return selected


def _plan_for_devices(plan, devices):
    by_id = {
        d["id"]: d
        for d in devices
    }
    combo = []

    for item in plan["combo"]:
        copied = dict(item)
        copied["selected_devices"] = tuple(
            by_id[d["id"]]
            for d in item["selected_devices"]
        )
        combo.append(copied)

    copied_plan = dict(plan)
    copied_plan["combo"] = tuple(combo)
    return copied_plan


def _record_plan(
    devices,
    workshop,
    process_id,
    plan,
    distance,
    work_records,
    move_records,
    timeline_records,
):
    process_start = plan["start_time"]

    for item in plan["combo"]:
        device_type = item["device_type"]
        duration = item["duration"]

        for device in item["selected_devices"]:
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
                timeline_records=timeline_records,
            )


def _sort_records(records, start_key, end_key):
    return sorted(
        records,
        key=lambda row: (
            row[start_key],
            row[end_key],
            row["设备编号"],
        ),
    )


def _apply_plan(devices, workshop, plan):
    process_start = plan["start_time"]

    for item in plan["combo"]:
        duration = item["duration"]

        for device in item["selected_devices"]:
            device["available"] = process_start + duration
            device["location"] = workshop


def _replay_sequence(sequence, create_devices_func):
    distance = build_symmetric_distance()
    devices = create_devices_func()

    job_index = {
        workshop: 0
        for workshop in JOBS
    }
    job_ready_time = {
        workshop: 0
        for workshop in JOBS
    }

    work_records = []
    move_records = []
    timeline_records = []

    for workshop in sequence:
        process_id, process_ops = JOBS[workshop][job_index[workshop]]
        plan = _best_parallel_allocation(
            process_ops=process_ops,
            workshop=workshop,
            devices=devices,
            job_ready_time=job_ready_time[workshop],
            distance=distance,
        )

        process_start = plan["start_time"]
        process_finish = plan["finish_time"]

        for item in plan["combo"]:
            device_type = item["device_type"]
            duration = item["duration"]

            for device in item["selected_devices"]:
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
                    timeline_records=timeline_records,
                )

        job_index[workshop] += 1
        job_ready_time[workshop] = process_finish

    work_records = sorted(
        work_records,
        key=lambda row: (
            row["起始时间_s"],
            row["结束时间_s"],
            row["设备编号"],
        ),
    )
    move_records = sorted(
        move_records,
        key=lambda row: (
            row["出发时间_s"],
            row["到达时间_s"],
            row["设备编号"],
        ),
    )
    timeline_records = sorted(
        timeline_records,
        key=lambda row: (
            row["开始时间_s"],
            row["结束时间_s"],
            row["设备编号"],
        ),
    )

    total_time = max(row["结束时间_s"] for row in work_records)

    return {
        "strategy": "beam_search",
        "seed": 0,
        "work_records": work_records,
        "move_records": move_records,
        "timeline_records": timeline_records,
        "total_time": total_time,
        "sequence": sequence,
    }


def schedule_beam(create_devices_func, device_counts, beam_width=150):
    distance = build_symmetric_distance()
    total_process_num = sum(len(process_list) for process_list in JOBS.values())

    initial_job_index = {
        workshop: 0
        for workshop in JOBS
    }
    initial_job_ready_time = {
        workshop: 0
        for workshop in JOBS
    }

    initial_devices = create_devices_func()
    states = [{
        "job_index": initial_job_index,
        "job_ready_time": initial_job_ready_time,
        "devices": initial_devices,
        "sequence": [],
        "finished": 0,
    }]

    for _ in range(total_process_num):
        next_states = []

        for state in states:
            for workshop, process_list in JOBS.items():
                next_index = state["job_index"][workshop]

                if next_index >= len(process_list):
                    continue

                process_id, process_ops = process_list[next_index]
                del process_id

                devices = copy.deepcopy(state["devices"])
                plan = _best_parallel_allocation(
                    process_ops=process_ops,
                    workshop=workshop,
                    devices=devices,
                    job_ready_time=state["job_ready_time"][workshop],
                    distance=distance,
                )
                _apply_plan(devices, workshop, plan)

                job_index = dict(state["job_index"])
                job_ready_time = dict(state["job_ready_time"])
                job_index[workshop] += 1
                job_ready_time[workshop] = plan["finish_time"]

                next_states.append({
                    "job_index": job_index,
                    "job_ready_time": job_ready_time,
                    "devices": devices,
                    "sequence": state["sequence"] + [workshop],
                    "finished": state["finished"] + 1,
                })

        unique_states = {}
        for state in next_states:
            signature = _state_signature(state["job_index"], state["devices"])
            score = _score_state(state["job_index"], state["devices"], device_counts)
            current = unique_states.get(signature)

            if current is None or score < current[0]:
                unique_states[signature] = (score, state)

        ranked = sorted(
            unique_states.values(),
            key=lambda item: item[0],
        )
        states = [
            item[1]
            for item in ranked[:beam_width]
        ]

    best_state = min(
        states,
        key=lambda state: max(d["available"] for d in state["devices"]),
    )

    return _replay_sequence(best_state["sequence"], create_devices_func)


def schedule_branch_bound_beam(
    create_devices_func,
    device_counts,
    beam_width=120,
    allocation_width=4,
):
    distance = build_symmetric_distance()
    total_process_num = sum(len(process_list) for process_list in JOBS.values())

    states = [{
        "job_index": {
            workshop: 0
            for workshop in JOBS
        },
        "job_ready_time": {
            workshop: 0
            for workshop in JOBS
        },
        "devices": create_devices_func(),
        "work_records": [],
        "move_records": [],
        "timeline_records": [],
        "finished": 0,
    }]

    for _ in range(total_process_num):
        next_states = []

        for state in states:
            for workshop, process_list in JOBS.items():
                next_index = state["job_index"][workshop]

                if next_index >= len(process_list):
                    continue

                process_id, process_ops = process_list[next_index]
                plans = _top_parallel_allocations(
                    process_ops=process_ops,
                    workshop=workshop,
                    devices=state["devices"],
                    job_ready_time=state["job_ready_time"][workshop],
                    distance=distance,
                    allocation_width=allocation_width,
                )

                for plan in plans:
                    devices = copy.deepcopy(state["devices"])
                    copied_plan = _plan_for_devices(plan, devices)

                    work_records = list(state["work_records"])
                    move_records = list(state["move_records"])
                    timeline_records = list(state["timeline_records"])

                    _record_plan(
                        devices=devices,
                        workshop=workshop,
                        process_id=process_id,
                        plan=copied_plan,
                        distance=distance,
                        work_records=work_records,
                        move_records=move_records,
                        timeline_records=timeline_records,
                    )

                    job_index = dict(state["job_index"])
                    job_ready_time = dict(state["job_ready_time"])
                    job_index[workshop] += 1
                    job_ready_time[workshop] = copied_plan["finish_time"]

                    next_states.append({
                        "job_index": job_index,
                        "job_ready_time": job_ready_time,
                        "devices": devices,
                        "work_records": work_records,
                        "move_records": move_records,
                        "timeline_records": timeline_records,
                        "finished": state["finished"] + 1,
                    })

        unique_states = {}
        for state in next_states:
            signature = _state_signature(state["job_index"], state["devices"])
            score = _score_state(state["job_index"], state["devices"], device_counts)
            current = unique_states.get(signature)

            if current is None or score < current[0]:
                unique_states[signature] = (score, state)

        ranked = sorted(
            unique_states.values(),
            key=lambda item: item[0],
        )
        states = [
            item[1]
            for item in ranked[:beam_width]
        ]

    best_state = min(
        states,
        key=lambda state: max(d["available"] for d in state["devices"]),
    )

    work_records = _sort_records(
        best_state["work_records"],
        "起始时间_s",
        "结束时间_s",
    )
    move_records = _sort_records(
        best_state["move_records"],
        "出发时间_s",
        "到达时间_s",
    )
    timeline_records = _sort_records(
        best_state["timeline_records"],
        "开始时间_s",
        "结束时间_s",
    )

    return {
        "strategy": "branch_bound_beam",
        "seed": 0,
        "work_records": work_records,
        "move_records": move_records,
        "timeline_records": timeline_records,
        "total_time": max(d["available"] for d in best_state["devices"]),
    }


def schedule_sequence_local_search(
    create_devices_func,
    initial_result,
    max_iterations=8000,
    random_seed=0,
    initial_temperature=5000,
    final_temperature=80,
):
    rng = random.Random(random_seed)

    if "sequence" not in initial_result:
        raise ValueError("initial_result must contain a workshop sequence")

    current_sequence = list(initial_result["sequence"])
    current_time = initial_result["total_time"]

    best_sequence = list(current_sequence)
    best_time = current_time
    best_result = initial_result

    cache = {
        "".join(current_sequence): initial_result
    }
    sequence_len = len(current_sequence)
    accepted_count = 0

    for iteration in range(1, max_iterations + 1):
        candidate_sequence = list(current_sequence)

        op = rng.randrange(4)
        i = rng.randrange(sequence_len)
        j = rng.randrange(sequence_len)

        if i == j:
            continue

        if op == 0:
            candidate_sequence[i], candidate_sequence[j] = (
                candidate_sequence[j],
                candidate_sequence[i],
            )
        elif op == 1:
            item = candidate_sequence.pop(i)
            candidate_sequence.insert(j, item)
        else:
            left = min(i, j)
            right = max(i, j)
            candidate_sequence[left:right + 1] = reversed(
                candidate_sequence[left:right + 1]
            )

        key = "".join(candidate_sequence)
        candidate_result = cache.get(key)

        if candidate_result is None:
            candidate_result = _replay_sequence(
                candidate_sequence,
                create_devices_func,
            )
            cache[key] = candidate_result

        candidate_time = candidate_result["total_time"]
        progress = iteration / max_iterations
        temperature = (
            initial_temperature * (1 - progress)
            + final_temperature * progress
        )

        accept = candidate_time < current_time
        if not accept:
            delta = candidate_time - current_time
            accept = rng.random() < math.exp(-delta / max(temperature, 1))

        if accept:
            current_sequence = candidate_sequence
            current_time = candidate_time
            accepted_count += 1

        if candidate_time < best_time:
            best_time = candidate_time
            best_sequence = list(candidate_sequence)
            best_result = candidate_result

    return {
        "strategy": "sequence_local_search",
        "seed": random_seed,
        "work_records": best_result["work_records"],
        "move_records": best_result["move_records"],
        "timeline_records": best_result["timeline_records"],
        "total_time": best_result["total_time"],
        "sequence": best_sequence,
        "accepted_count": accepted_count,
    }
