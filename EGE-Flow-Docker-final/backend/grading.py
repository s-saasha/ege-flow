"""Validation and deterministic scoring for current and stored question snapshots."""
from decimal import Decimal, InvalidOperation
import re
from fastapi import HTTPException


def valid_answer(question, value):
    kind = question['type']
    if kind in ('text', 'table'):
        if not isinstance(value, str) or len(value) > 2000:
            raise HTTPException(422, 'Проверьте формат ответа')
        if kind == 'text' and value.strip() and not re.fullmatch(r'[wxyzWXYZ]{4}', value.strip()):
            raise HTTPException(422, 'Введите четыре латинские буквы w, x, y, z в нужном порядке')
        if kind == 'table':
            tokens = value.split()
            limit = question['answer_rows'] * question['answer_columns']
            if len(tokens) > limit or any(not re.fullmatch(r'[+-]?\d+|_', token) for token in tokens):
                raise HTTPException(422, f'Введите до {limit} целых чисел. Пропущенную ячейку обозначьте знаком _')
        return value
    if kind == 'numeric':
        if not isinstance(value, str) or len(value) > 100:
            raise HTTPException(422, 'Введите число, например 19 или 0,5')
        if not value.strip():
            return ''
        if not re.fullmatch(r'[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)', value.strip()):
            raise HTTPException(422, 'Введите число, например 19 или 0,5')
        try:
            if not Decimal(value.strip().replace(',', '.')).is_finite():
                raise InvalidOperation
        except InvalidOperation:
            raise HTTPException(422, 'Введите конечное число')
    elif kind == 'single':
        if not isinstance(value, str) or value not in ['', *[option['id'] for option in question['options']]]:
            raise HTTPException(422, 'Выберите один вариант')
    elif not isinstance(value, list) or len(value) > len(question['options']) or not set(value) <= set(option['id'] for option in question['options']):
        raise HTTPException(422, 'Выберите варианты из списка')
    return value


def table_values(value):
    return [int(token) if re.fullmatch(r'[+-]?\d+', token) else None for token in str(value).split()]


def correct(question, value):
    if value is None or value == '' or value == []:
        return False
    kind = question['type']
    if kind == 'numeric':
        try:
            return Decimal(str(value).strip().replace(',', '.')) == Decimal(str(question['correct_answer']).replace(',', '.'))
        except InvalidOperation:
            return False
    if kind == 'multiple':
        return set(value) == set(question['correct_answer'])
    if kind == 'table':
        return table_values(value) == table_values(question['correct_answer'])
    if kind == 'text':
        return str(value).strip().lower() == question['correct_answer'].lower()
    return value == question['correct_answer']


def earned(question, value):
    if correct(question, value):
        return question['points']
    grading = question.get('grading')
    if grading not in ('pair_partial', 'four_partial') or not isinstance(value, str):
        return 0
    actual = table_values(value)
    expected = table_values(question['correct_answer'])
    if len(actual) > len(expected):
        return 0
    actual += [None] * (len(expected) - len(actual))
    matches = sum(left == right for left, right in zip(actual, expected))
    if grading == 'pair_partial':
        return int(matches == 1 or actual == list(reversed(expected)))
    row_correct = [actual[i:i+2] == expected[i:i+2] for i in (0, 2)]
    swapped_row = any(actual[i:i+2] == list(reversed(expected[i:i+2])) and row_correct[1-i//2] for i in (0, 2))
    return int(matches == 3 or any(row_correct) or swapped_row)
