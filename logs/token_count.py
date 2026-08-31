
INPUT_PRICE_PER_M = 6.00
OUTPUT_PRICE_PER_M = 24.00

def calculate_cost(usage):
    input_tokens = usage.input_tokens
    output_tokens = usage.output_tokens
    input_cost = (input_tokens / 1_000_000) * INPUT_PRICE_PER_M
    output_cost = (output_tokens / 1_000_000) * OUTPUT_PRICE_PER_M
    return input_cost + output_cost, input_tokens, output_tokens
