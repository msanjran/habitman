'''
    Defining objects...
'''

from dataclasses import dataclass
from collections import defaultdict
import sqlite3 
from typing import Self

@dataclass
class Habit:
    habit_id: int
    parent_id: int | None
    name: str

@dataclass
class Metric:
    metric_id: int
    habit_id: int
    name: str
    type: str
    unit: str | None

@dataclass
class Instance:
    instance_id: int
    habit_id: int
    occurred_at: str
    logged_at: str
    note: str | None

@dataclass
class InstanceValue:
    instance_id: int
    metric_id: int
    value_num: float | None
    value_text: str | None

    @property
    def value(self) -> float | str | None:
        if self.value_num is not None:
            return self.value_num
        elif self.value_text:
            return self.value_text
        else:
            raise ValueError(f"Unrecognised value handling for (instance_id, metric_id): {self.instance_id, self.metric_id}")
        

class HabitTree:
    def __init__(self, habits: list[Habit]):
        self.habits = habits
        self.by_id = {habit.habit_id: habit for habit in self.habits}
        self.children = defaultdict(list)
        for habit in self.habits:
            self.children[habit.parent_id].append(habit)

    def get_ancestry(self, start_id: int | None) -> list[Habit]:
        '''
            given start id... -> list ancestry
            assumes the start_id is already a parent..
        '''
        ancestors = []
        safeguard = 0
        while (start_id is not None and safeguard < 10):
            current = self.by_id[start_id]
            ancestors.append(current)
            start_id = current.parent_id
            safeguard += 1
        return ancestors[::-1]

    def get_descendants(self, start_id: int | None) -> list[Habit]:
        '''
            All habits below start_id (not including it), in tree order.
            start_id=None starts at the root (i.e., every habit)
        '''
        result = []
        for child in self.children.get(start_id, []):
            result.append(child)
            result.extend(self.get_descendants(child.habit_id))   # then everything under that child
        return result
            
    # @classmethod
    # def from_db(cls, conn: sqlite3.Connection) -> Self:
    #     return cls(list_habits(conn))
    


    
