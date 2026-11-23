---
id: mehta-lesson-plan-ds
title: "Lesson Plan: Data Structures, SE AI&ML Semester III, Odd Semester 2026-27"
scope: private
owner: faculty_mehta
format: docx
doc_type: plan
issued_by: Prof. Anita Mehta, Department of AI & ML
issued_on: 2026-07-08
---

# Lesson Plan: Data Structures, SE AI&ML Semester III, Odd Semester 2026-27

This is the lecture-wise lesson plan for Data Structures (theory) for SE AI&ML Division A in the odd semester 2026-27. Classes begin on Monday 13 July 2026 and the last teaching day is Friday 30 October 2026. The plan has 45 lectures in 6 modules, with planned dates, topics, course outcome (CO) mapping, teaching method and assignments. It is part of the course file and is reviewed by the HoD at the start of the semester. Prepared by Prof. Anita Mehta (anita.mehta@tcet.example, Ext. 2317).

## 1. Course Details

### 1.1 Course Information
- Course: Data Structures (theory), Semester III, B.Tech AI & ML.
- Class: SE AI&ML Division A, 30 students.
- Course teacher: Prof. Anita Mehta.
- Lecture slots: Monday 11:15 to 12:15, Wednesday 09:15 to 10:15, Friday 14:00 to 15:00, Room 503, A-Block.
- Extra lectures: 5 Saturday lectures (10:00 to 11:00, Room 503) to make up for holidays and complete the syllabus.

### 1.2 Lecture Count
| Item | Count |
|---|---|
| Regular slots (Monday, Wednesday, Friday) excluding ISE weeks | 42 |
| Slots lost to holidays (14 September 2026, Ganesh Chaturthi; 2 October 2026, Gandhi Jayanti) | 2 |
| Regular lectures available | 40 |
| Extra Saturday lectures (1 August, 12 September, 26 September, 17 October, 24 October 2026) | 5 |
| Total planned lectures | 45 |

No lectures are planned in the ISE-1 week (24 to 29 August 2026) or the ISE-2 week (5 to 10 October 2026).

### 1.3 Evaluation Scheme
- ISE: 20 marks (average of ISE-1 and ISE-2, each out of 20).
- Continuous Assessment (CA): 20 marks (breakdown in Section 4.2).
- ESE: 60 marks, 3 hours.

## 2. Course Outcomes

| CO | Statement | Modules | Lectures |
|---|---|---|---|
| CO1 | Explain data structure concepts and ADTs, and analyse the time and space complexity of algorithms | 1 | 5 |
| CO2 | Implement stacks and queues using arrays and apply them to expression conversion, evaluation and scheduling problems | 2 | 10 |
| CO3 | Implement singly, doubly and circular linked lists and use them to build other data structures | 3 | 8 |
| CO4 | Construct and operate on binary trees, BSTs, AVL trees, B-trees and heaps | 4 | 11 |
| CO5 | Apply graph algorithms, searching, sorting and hashing techniques to solve problems | 5 and 6 | 11 |

## 3. Lecture Plan

Teaching method codes are explained in Section 6.1.

### 3.1 Module 1: Introduction to Data Structures (Lectures 1 to 5)
| L. No. | Planned Date | Topic | CO | Method |
|---|---|---|---|---|
| 1 | Mon 13 Jul 2026 | Data, data types and the need for data structures; course overview and CO discussion | CO1 | CT |
| 2 | Wed 15 Jul 2026 | Classification: primitive and non-primitive, linear and non-linear; operations on data structures | CO1 | PPT |
| 3 | Fri 17 Jul 2026 | Abstract Data Type (ADT); array as an ADT; structures and pointers in C (recap) | CO1 | LC |
| 4 | Mon 20 Jul 2026 | Algorithm analysis: time and space complexity; Big O, Omega and Theta notations | CO1 | CT |
| 5 | Wed 22 Jul 2026 | Complexity of common operations; dynamic memory allocation (malloc, calloc, free) | CO1 | LC |

### 3.2 Module 2: Stacks and Queues (Lectures 6 to 15)
| L. No. | Planned Date | Topic | CO | Method |
|---|---|---|---|---|
| 6 | Fri 24 Jul 2026 | Stack ADT; array implementation of push, pop and peek | CO2 | LC |
| 7 | Mon 27 Jul 2026 | Stack applications: parenthesis matching, string reversal | CO2 | TPS |
| 8 | Wed 29 Jul 2026 | Infix, prefix and postfix notations; infix to postfix conversion | CO2 | CT |
| 9 | Fri 31 Jul 2026 | Evaluation of postfix expressions; infix to prefix conversion | CO2 | CT |
| 10 | Sat 1 Aug 2026 | Recursion and the call stack; Tower of Hanoi | CO2 | VIS |
| 11 | Mon 3 Aug 2026 | Queue ADT; linear queue using arrays; overflow and underflow | CO2 | LC |
| 12 | Wed 5 Aug 2026 | Circular queue: implementation and applications | CO2 | VIS |
| 13 | Fri 7 Aug 2026 | Priority queue (array based); double-ended queue (deque) | CO2 | PPT |
| 14 | Mon 10 Aug 2026 | Queue applications: CPU scheduling simulation, BFS preview | CO2 | TPS |
| 15 | Wed 12 Aug 2026 | Module 2 problem-solving session and Quiz 1 | CO2 | QZ |

### 3.3 Module 3: Linked Lists (Lectures 16 to 23)
| L. No. | Planned Date | Topic | CO | Method |
|---|---|---|---|---|
| 16 | Fri 14 Aug 2026 | Linked list ADT; singly linked list creation and traversal | CO3 | LC |
| 17 | Mon 17 Aug 2026 | Singly linked list insertion and deletion (beginning, end, position) | CO3 | LC |
| 18 | Wed 19 Aug 2026 | Singly linked list search, reversal and concatenation | CO3 | TPS |
| 19 | Fri 21 Aug 2026 | Circular linked list | CO3 | VIS |
| 20 | Mon 31 Aug 2026 | Doubly linked list insertion and deletion | CO3 | LC |
| 21 | Wed 2 Sep 2026 | Stack and queue using linked lists | CO3 | LC |
| 22 | Fri 4 Sep 2026 | Polynomial representation and addition using linked lists | CO3 | CT |
| 23 | Mon 7 Sep 2026 | Tutorial: arrays versus linked lists; GATE-style problems | CO3 | TUT |

### 3.4 Module 4: Trees (Lectures 24 to 34)
| L. No. | Planned Date | Topic | CO | Method |
|---|---|---|---|---|
| 24 | Wed 9 Sep 2026 | Tree terminology; binary tree; array and linked representation | CO4 | CT |
| 25 | Fri 11 Sep 2026 | Binary tree traversals: inorder, preorder, postorder (recursive) | CO4 | VIS |
| 26 | Sat 12 Sep 2026 | Non-recursive and level-order traversal; building a tree from traversals | CO4 | TPS |
| 27 | Wed 16 Sep 2026 | Binary search tree: search and insert | CO4 | LC |
| 28 | Fri 18 Sep 2026 | BST deletion (three cases) | CO4 | LC |
| 29 | Mon 21 Sep 2026 | Expression trees; threaded binary tree (concept) | CO4 | CT |
| 30 | Wed 23 Sep 2026 | AVL tree: balance factor, LL and RR rotations | CO4 | VIS |
| 31 | Fri 25 Sep 2026 | AVL LR and RL rotations; insertion examples | CO4 | FC |
| 32 | Sat 26 Sep 2026 | B-tree of order m: insertion | CO4 | CT |
| 33 | Mon 28 Sep 2026 | Max-heap and min-heap; heap operations; Huffman coding | CO4 | PPT |
| 34 | Wed 30 Sep 2026 | Module 4 tutorial and Quiz 2 | CO4 | QZ |

### 3.5 Module 5: Graphs (Lectures 35 to 40)
| L. No. | Planned Date | Topic | CO | Method |
|---|---|---|---|---|
| 35 | Mon 12 Oct 2026 | Graph terminology; adjacency matrix and adjacency list | CO5 | CT |
| 36 | Wed 14 Oct 2026 | Breadth-first search (BFS) | CO5 | VIS |
| 37 | Fri 16 Oct 2026 | Depth-first search (DFS) | CO5 | VIS |
| 38 | Sat 17 Oct 2026 | Minimum spanning tree: Prim's and Kruskal's algorithms | CO5 | CT |
| 39 | Mon 19 Oct 2026 | Shortest path: Dijkstra's algorithm | CO5 | LC |
| 40 | Wed 21 Oct 2026 | Topological sort; applications of graphs | CO5 | TPS |

### 3.6 Module 6: Searching, Sorting and Hashing (Lectures 41 to 45)
| L. No. | Planned Date | Topic | CO | Method |
|---|---|---|---|---|
| 41 | Fri 23 Oct 2026 | Linear search and binary search; complexity | CO5 | LC |
| 42 | Sat 24 Oct 2026 | Bubble, selection and insertion sort | CO5 | VIS |
| 43 | Mon 26 Oct 2026 | Merge sort and quick sort | CO5 | LC |
| 44 | Wed 28 Oct 2026 | Hashing: hash functions; collision resolution (linear probing, quadratic probing, chaining) | CO5 | CT |
| 45 | Fri 30 Oct 2026 | Course revision, CO attainment discussion, previous ESE paper solving | CO1 to CO5 | TUT |

## 4. Assignments and Continuous Assessment

### 4.1 Planned Assignments
Each assignment is marked out of 10 and scaled to 2.5 marks. Submissions are handwritten, in the assignment book, to the course teacher.

| No. | Coverage | Issued on | Due date | CO |
|---|---|---|---|---|
| Assignment 1 | Modules 1 and 2: complexity, stack and queue problems | Mon 3 Aug 2026 | Mon 17 Aug 2026 | CO1, CO2 |
| Assignment 2 | Module 3: linked list programs and dry runs | Wed 2 Sep 2026 | Fri 18 Sep 2026 | CO3 |
| Assignment 3 | Module 4: tree construction, BST and AVL rotations | Wed 23 Sep 2026 | Fri 16 Oct 2026 | CO4 |
| Assignment 4 | Modules 5 and 6: graph traversal, MST, sorting and hashing | Wed 21 Oct 2026 | Wed 28 Oct 2026 | CO5 |

Late submission rule: up to 3 days late is accepted with a deduction of 2 marks (out of 10); after that the assignment is marked 0.

### 4.2 Continuous Assessment Breakdown (20 marks)
| Component | Marks | When |
|---|---|---|
| Assignments 1 to 4 (2.5 each) | 10 | As in Section 4.1 |
| Quiz 1 (Module 2) and Quiz 2 (Module 4), average of the two | 5 | 12 August 2026 and 30 September 2026 |
| Course mini project (menu-driven C program using at least two data structures, in groups of 3) with demo | 5 | Demo in practical sessions, 19 to 23 October 2026 |
| Total | 20 | |

## 5. ISE Coverage
| Test | Dates (institute window) | Syllabus |
|---|---|---|
| ISE-1 | 24 to 29 August 2026 | Modules 1 and 2 (Lectures 1 to 15) |
| ISE-2 | 5 to 10 October 2026 | Modules 3 and 4 (Lectures 16 to 34) |

Modules 5 and 6 (Lectures 35 to 45) are assessed only in the ESE, along with the full syllabus.

## 6. Teaching Methods and Resources

### 6.1 Teaching Method Codes
| Code | Method | Lectures using it |
|---|---|---|
| CT | Chalk and talk | 11 |
| PPT | Slides with worked examples | 3 |
| LC | Live coding in C on the projector | 13 |
| VIS | Algorithm visualisation and animation tools | 8 |
| TPS | Think-pair-share | 5 |
| FC | Flipped classroom (video shared one day before) | 1 |
| QZ | Quiz with discussion | 2 |
| TUT | Tutorial and problem solving | 2 |

### 6.2 Resources
- T1: Data Structures Using C, 2nd edition, Oxford University Press.
- T2: Fundamentals of Data Structures in C, 2nd edition, Universities Press.
- Course page on the institute LMS with slides, lecture notes, recorded live-coding sessions and previous question papers.
- Practical sessions (separate course) follow the same module order, one week behind theory.

## 7. Review and Approval
- Prepared by: Prof. Anita Mehta, Course Teacher, 8 July 2026.
- Reviewed by: Prof. Deepak Chorge, Module Coordinator, 10 July 2026.
- Approved by: Dr. Sunil Verma, HoD, AI & ML, 10 July 2026.
- Mid-semester review of coverage: planned on 2 September 2026 by the HoD. Deviations of more than 3 lectures are to be recovered through extra lectures.
