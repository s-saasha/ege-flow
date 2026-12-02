"""Original small teaching bank. Not a certified FIPI/exam bank."""
from decimal import Decimal

def number_text(value):
    """One display policy for correct and incorrect numeric options."""
    text=format(Decimal(str(value)), 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text
SUBJECTS = [dict(id=1, name='Математика', icon='∑'), dict(id=2, name='Информатика', icon='⌘')]
TOPICS = [dict(id=i+1, subject_id=1 if i<4 else 2, name=n) for i,n in enumerate([
    'Уравнения', 'Производная', 'Теория вероятностей', 'Планиметрия',
    'Системы счисления', 'Алгебра логики', 'Алгоритмы', 'Программирование'])]
QUESTIONS = {}
CARDS = {}
THEORY = [
    [('Линейное уравнение','Чтобы решить ax + b = c, вычислите x = (c − b) / a, если a ≠ 0.'),('Квадратное уравнение','Для ax² + bx + c = 0 дискриминант D = b² − 4ac.'),('Проверка корня','Подставьте найденное значение в исходное уравнение.')],
    [('Производная степенной функции','(xⁿ)′ = n · xⁿ⁻¹. Например, (x³)′ = 3x².'),('Производная суммы','(f + g)′ = f′ + g′.'),('Производная константы','Производная постоянной равна нулю.')],
    [('Классическая вероятность','P(A) = m / n, если все n исходов равновозможны, а m благоприятны.'),('Противоположное событие','P(не A) = 1 − P(A).'),('Независимые события','P(A и B) = P(A) · P(B) для независимых событий.')],
    [('Площадь прямоугольника','S = a · b.'),('Площадь треугольника','S = a · h / 2.'),('Теорема Пифагора','В прямоугольном треугольнике a² + b² = c², где c — гипотенуза.')],
    [('Двоичная запись','Число 101₂ равно 1·2² + 0·2¹ + 1·2⁰ = 5.'),('Основание системы','В системе с основанием b используются цифры от 0 до b−1.'),('Разряд числа','Вес разряда с номером k равен bᵏ, нумерация начинается справа с нуля.')],
    [('Конъюнкция','A И B истинно, только когда истинны оба высказывания.'),('Дизъюнкция','A ИЛИ B ложно, только когда ложны оба высказывания.'),('Отрицание','НЕ A меняет значение истинности на противоположное.')],
    [('Цикл со счётчиком','Количество повторений определяется границами диапазона.'),('Оценка сложности','Один проход по n элементам обычно требует O(n) операций.'),('Накопление суммы','Начните с s = 0 и прибавляйте каждое значение к s.')],
    [('Целочисленное деление','В Python a // b возвращает результат деления с округлением вниз.'),('Остаток от деления','a % b — остаток. Например, 17 % 5 = 2.'),('Диапазон range','range(n) даёт целые от 0 до n−1.')]
]
def example(topic, n):
    if topic == 1: return f'Решите уравнение 3x + {n} = {n+3*(n+2)}.', str(n+2), 'Перенесите слагаемое в правую часть и разделите на 3.'
    if topic == 2: return f'Найдите значение производной функции f(x) = x² + {n}x в точке x = 3.', str(6+n), 'f′(x) = 2x + '+str(n)+'. Подставьте x = 3.'
    if topic == 3: return f'В коробке 20 шаров, из них {n} красных. Найдите вероятность достать красный шар.', str(n/20), 'Разделите число красных шаров на общее число шаров: '+str(n)+' / 20.'
    if topic == 4: return f'Стороны прямоугольника равны {n} и {n+3}. Найдите его площадь.', str(n*(n+3)), 'Площадь прямоугольника равна произведению сторон.'
    if topic == 5: return f'Переведите число {bin(n+8)[2:]} из двоичной системы в десятичную.', str(n+8), 'Сложите веса разрядов, в которых стоит единица.'
    if topic == 6: return f'Сколько целых x от 1 до {n+8} включительно удовлетворяют условию (x > 3) И (x < {n+6})?', str(n+2), 'Подходят целые от 4 до '+str(n+5)+' включительно.'
    if topic == 7: return f'Алгоритм начинает с s = 0 и прибавляет числа от 1 до {n+3} включительно. Чему равно s?', str((n+3)*(n+4)//2), 'Используйте формулу суммы: k(k + 1) / 2.'
    return f'Чему равно значение выражения {n*5+3} // 5 в Python?', str(n), 'Операция // возвращает целую часть частного для положительных чисел.'

for topic in TOPICS:
    t=topic['id']
    for n in range(1,25):
        text,answer,explanation=example(t,n if t!=3 else (n-1)%19+1)
        # Two candidates per each of twelve demonstration exam positions.
        qid=t*1000+n
        kind='numeric'
        options=[]
        correct=answer
        if n>14:
            kind='single'
            numeric=Decimal(answer)
            answer=number_text(numeric)
            values=[number_text(numeric+offset) for offset in (0,1,2)]
            shift=qid%3
            values=values[-shift:]+values[:-shift] if shift else values
            options=[dict(id=str(j),text=str(v)) for j,v in enumerate(values)]
            correct=str(values.index(answer))
        if n==14:
            kind='multiple';text='Выберите все чётные числа.'
            options=[dict(id='a',text='2'),dict(id='b',text='3'),dict(id='c',text='8')]
            correct=['a','c'];explanation='Чётные числа делятся на 2 без остатка: 2 и 8.'
        QUESTIONS[qid]=dict(id=qid,topic_id=t,subject_id=topic['subject_id'],exam_number=(n-1)%12+1,text=text,type=kind,options=options,correct_answer=correct,explanation=explanation,points=1)
    for n,(front,back) in enumerate(THEORY[t-1],1):
        cid=t*100+n
        CARDS[cid]=dict(id=cid,topic_id=t,front=front,back=back)
