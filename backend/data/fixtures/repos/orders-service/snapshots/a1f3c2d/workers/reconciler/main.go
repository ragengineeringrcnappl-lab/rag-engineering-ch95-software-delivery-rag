package main

import "fmt"

// reconcile counts unacknowledged reservations that the worker will replay.
func reconcile(pending []string) int {
	count := 0
	for _, id := range pending {
		if id != "" {
			count++
		}
	}
	return count
}

func main() {
	fmt.Println("reconciled", reconcile([]string{"r1", "", "r3"}))
}
