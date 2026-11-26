# Seed data to check against neetcode.io

`problems.json` was compiled by hand, not scraped from neetcode.io. Here's what to check.
Fix anything wrong directly in `problems.json`, then run `./run.sh check`.

## Fairly confident
- **The 150 problems and their topic groups.** These match the NeetCode 150.
- **The 75 Blind 75 tags.** They match the original Blind 75: 10 Array, 5 Binary, 11 DP, 8 Graph, 5 Interval, 6 Linked List, 4 Matrix, 10 String, 14 Tree, plus 1 Heap problem not counted elsewhere.
- **LeetCode URLs.** They're standard LeetCode slugs.

## Check these

### 1. NeetCode URL slugs (most likely to be wrong)
NeetCode uses its own slugs (e.g. Two Sum → `two-integer-sum`). These are the least certain. If one 404s, open the problem on neetcode.io and copy the slug from the address bar.

- Arrays & Hashing: `string-encode-and-decode`, `products-of-array-discluding-self`, `top-k-elements-in-list`
- Sliding Window: `longest-repeating-substring-with-replacement`, `minimum-window-with-characters`, `permutation-string`, `longest-substring-without-duplicates`
- Binary Search: `find-target-in-rotated-sorted-array`, `search-2d-matrix`, `eating-bananas`
- Linked List: `linked-list-cycle-detection`, `reorder-linked-list`, `remove-node-from-end-of-linked-list`, `copy-linked-list-with-random-pointer`, `find-duplicate-integer`, `merge-k-sorted-linked-lists`
- Trees: `depth-of-binary-tree`, `binary-tree-diameter`, `same-binary-tree`, `subtree-of-a-binary-tree`, `lowest-common-ancestor-in-binary-search-tree`, `level-order-traversal-of-binary-tree`, `kth-smallest-integer-in-bst`, `binary-tree-from-preorder-and-inorder-traversal`
- Heap: `kth-largest-integer-in-a-stream`, `task-scheduling`, `design-twitter-feed`, `find-median-in-a-data-stream`
- Tries: `implement-prefix-tree`, `design-word-search-data-structure`, `search-for-word-ii`
- Backtracking: `combination-target-sum`, `combination-target-sum-ii`, `search-for-word`, `combinations-of-a-phone-number`
- Graphs: `count-number-of-islands`, `islands-and-treasure` (Walls and Gates), `rotting-fruit`, `valid-tree`, `count-connected-components`
- Advanced Graphs: `reconstruct-flight-path`, `min-cost-to-connect-points`, `foreign-dictionary` (Alien Dictionary), `cheapest-flight-path`
- 2-D DP: `count-paths`, `buy-and-sell-crypto-with-cooldown`, `longest-increasing-path-in-matrix`, `count-subsequences` (Distinct Subsequences)
- Greedy: `merge-triplets-to-form-target`
- Intervals: `insert-new-interval`, `meeting-schedule`, `meeting-schedule-ii`, `minimum-interval-including-query`
- Math & Geometry: `rotate-matrix`, `set-zeroes-in-matrix`, `non-cyclical-number` (Happy Number), `count-squares` (Detect Squares), `pow-x-n`
- Bit Manipulation: `number-of-one-bits`

### 2. Topic placement
NeetCode has moved a few problems between topics over time. Check:
- **Find the Duplicate Number**: in Linked List (Floyd's cycle detection), where NeetCode has it.
- **Maximum Subarray** and **Jump Game**: in Greedy, where NeetCode has them. Some sites list them under DP.
- **Longest Palindromic Substring**, **Palindromic Substrings**, **Maximum Product Subarray**: in 1-D DP.
- **Missing Number**, **Reverse Integer**: in Bit Manipulation.
- **Kth Largest Element in an Array**: in Heap.

### 3. Difficulty labels
These follow current LeetCode labels. Worth double-checking:
- **Edit Distance**: Medium. LeetCode used to label it Hard.
- **Two Sum II**: Medium.
- **Subtree of Another Tree**: Easy.

### 4. LeetCode Premium problems
Walls and Gates, Graph Valid Tree, Number of Connected Components, Alien Dictionary, Meeting Rooms I/II and Encode and Decode Strings are Premium on LeetCode. They're free on neetcode.io, so use the NeetCode link for those.

### 5. Solution videos
`video_url` is empty for every problem. The app links to the NeetCode problem page, which embeds the video, plus a YouTube search. For direct video links, paste them into `video_url`.

## Notes on the resulting plan (from `./run.sh check`)
- Phase 1 has **no Heap or Advanced Graphs problems**. The Blind 75's only Heap-only problem (Find Median from Data Stream) and its only Advanced Graphs problem (Alien Dictionary) are Hards, so they go to the Hard pool. Top K Frequent Elements and Merge K Sorted Lists are filed under Arrays & Hashing and Linked List.
- Phase 1: 68 problems. Phase 2: 61. Hard pool: 21.
