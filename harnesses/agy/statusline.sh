#!/bin/bash
set -u

payload="$(cat)" || exit 0

workspace_dir="$(printf '%s' "$payload" | jq -r '
	(.workspace.current_dir // .cwd // "") | select(type == "string")
' 2>/dev/null)" || workspace_dir=""
project=""
branch=""
if [ -n "$workspace_dir" ]; then
	project="$(basename "$workspace_dir")"
	branch="$(git -C "$workspace_dir" symbolic-ref --quiet --short HEAD 2>/dev/null)" || branch=""
fi

session_id="$(printf '%s' "$payload" | jq -r '
	(.conversation_id // .session_id // "")
	| select(type == "string")
	| select(test("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$"))
' 2>/dev/null)" || session_id=""
metrics=null
if [ -n "$session_id" ]; then
	metrics_path="$HOME/.gemini/antigravity-cli/brain/$session_id/.system_generated/logs/statusline-metrics.json"
	if [ -f "$metrics_path" ]; then
		metrics="$(jq -c 'if type == "object" then . else null end' "$metrics_path" 2>/dev/null)" || metrics=null
	fi
fi

if ! output="$(
	printf '%s' "$payload" | jq -r --arg project "$project" --arg branch "$branch" --argjson metrics "${metrics:-null}" '
		def clean_text:
			if type == "string" then gsub("[\\r\\n\\t]"; " ") | gsub("  +"; " ") else "" end;

		def one_decimal:
			. * 10 | round | . / 10 | tostring | if contains(".") then . else . + ".0" end;

		def remaining_percent:
			if (.remaining_fraction | type) == "number" then
				([0, ([100, (.remaining_fraction * 100)] | min)] | max | round | tostring) + "%"
			else
				"--"
			end;

		def reset_seconds:
			. as $quota
			| if (.reset_time | type) == "string" then
				try ((.reset_time | fromdateiso8601) - now) catch ($quota.reset_in_seconds // null)
			  elif (.reset_in_seconds | type) == "number" then
				.reset_in_seconds
			  else
				null
			  end;

		def duration:
			([0, .] | max | floor) as $seconds
			| if $seconds < 60 then
				"<1m"
			  elif $seconds < 3600 then
				(($seconds / 60 | floor | tostring) + "m")
			  elif $seconds < 86400 then
				($seconds / 3600 | floor) as $hours
				| (($seconds % 3600) / 60 | floor) as $minutes
				| ($hours | tostring) + "h" + (if $minutes > 0 then " " + ($minutes | tostring) + "m" else "" end)
			  else
				($seconds / 86400 | floor) as $days
				| (($seconds % 86400) / 3600 | floor) as $hours
				| ($days | tostring) + "d" + (if $hours > 0 then " " + ($hours | tostring) + "h" else "" end)
			  end;

		def quota($key; $label):
			.quota[$key] as $quota
			| if ($quota | type) == "object" then
				($label + " " + ($quota | remaining_percent))
				+ (($quota | reset_seconds) as $seconds
					| if ($seconds | type) == "number" then " ↻ " + ($seconds | duration) else "" end)
			  else
				$label + " --"
			  end;

		def context_usage:
			if (.context_window | type) == "object" then
				if (.context_window.used_percentage | type) == "number" then
					"CTX " + ([0, ([100, .context_window.used_percentage] | min)] | max | round | tostring) + "%"
				elif (.context_window.total_input_tokens | type) == "number"
					and (.context_window.context_window_size | type) == "number"
					and .context_window.context_window_size > 0 then
					"CTX " + ([0, ([100, (.context_window.total_input_tokens * 100 / .context_window.context_window_size)] | min)] | max | round | tostring) + "%"
				else
					"CTX --"
				end
			else
				"CTX --"
			end;

		def cache_hit_rate:
			.context_window.current_usage as $usage
			| if ($usage.input_tokens | type) == "number" and $usage.input_tokens >= 0
				and ($usage.cache_read_input_tokens | type) == "number" and $usage.cache_read_input_tokens >= 0
				and (($usage.cache_creation_input_tokens // 0) | type) == "number"
				and ($usage.cache_creation_input_tokens // 0) >= 0 then
				($usage.input_tokens + $usage.cache_read_input_tokens + ($usage.cache_creation_input_tokens // 0)) as $total
				| if $total > 0 then "CACHE " + ($usage.cache_read_input_tokens * 100 / $total | one_decimal) + "%"
				  else "CACHE --" end
			  else "CACHE --" end;

		def output_tps:
			.context_window.current_usage as $usage
			| if ($metrics.tps | type) == "number" and $metrics.tps > 0
				and $metrics.usage == ($usage | {input_tokens, output_tokens, cache_read_input_tokens}) then
				"TPS " + ($metrics.tps | one_decimal)
			  else "TPS --" end;

		($project | clean_text) as $project
		| ($branch | clean_text) as $branch
		| ($project + (if $branch != "" then "(" + $branch + ")" else "" end)) as $location
		| (.model.display_name // .model.id // "agy" | clean_text) as $model
		| (context_usage + " │ " + cache_hit_rate + " │ " + output_tps) as $ctx
		| quota("gemini-5h"; "5H") as $five_hour
		| quota("gemini-weekly"; "7D") as $weekly
		| ($five_hour + " │ " + $weekly) as $limits
		| ($ctx + " │ " + $limits) as $metrics
		| ((.terminal_width // 80) | if type == "number" then floor else 80 end | if . < 1 then 80 else . end) as $width
		| ($model + " │ " + $metrics) as $full
		| ($location + " │ " + $full) as $with_location
		| if $location != "" and ($with_location | length) <= $width then
			$with_location
		  elif ($full | length) <= $width then
			$full
		  elif ($width - ($metrics | length) - 3) >= 8 then
			($width - ($metrics | length) - 3) as $model_width
			| ($model[0:($model_width - 1)] + "… │ " + $metrics)
		  elif ($metrics | length) <= $width then
			$metrics
		  elif ($limits | length) <= $width then
			$limits
		  elif $width > 1 then
			$limits[0:($width - 1)] + "…"
		  else
			$limits[0:$width]
		  end
	' 2>/dev/null
)"; then
	output="agy │ CTX -- │ CACHE -- │ TPS -- │ 5H -- │ 7D --"
fi

printf '%s\n' "$output"
