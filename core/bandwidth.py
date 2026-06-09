def check_bandwidth_feasibility(addr_size_list, freq):
    if not addr_size_list:
        return True

    sorted_items = sorted(addr_size_list, key=lambda item: item[0])
    total_bytes = 0
    num_blocks = 1
    current_start = sorted_items[0][0]
    current_end = current_start + max(4, sorted_items[0][1])

    for addr, size in sorted_items[1:]:
        span_size = max(4, size)
        if addr - current_end <= 256:
            current_end = max(current_end, addr + span_size)
        else:
            total_bytes += current_end - current_start
            current_start = addr
            current_end = addr + span_size
            num_blocks += 1

    total_bytes += current_end - current_start
    virtual_bytes_per_read = total_bytes + (num_blocks * 375)
    return (virtual_bytes_per_read * freq) <= 750000
