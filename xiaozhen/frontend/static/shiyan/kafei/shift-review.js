function coffeeBooking(booking, visit) {
  const box = document.createElement('div');
  box.className = 'coffee-booking';
  const title = document.createElement('strong');
  title.textContent = booking.customer + ' · 团体自提预约';
  const message = document.createElement('p');
  message.textContent = '“我们 ' + booking.date.slice(5) + ' 会有 ' + booking.cups + ' 人，每人一杯，分批到店，按实际取杯付款。” 这批人是新增来客。原预测只含平常客流，请核对当天的原料和班表。';
  const button = document.createElement('button');
  button.type = 'button'; button.textContent = '查看预约当天'; button.onclick = visit;
  box.append(title, message, button);
  return box;
}

/* 结账后用当天实际来客重算一项安排，签过的订单和成绩继续使用原值。 */
function coffeeShiftReview(day, sim, staffLimit) {
  const box = document.createElement('section');
  box.className = 'coffee-shift';
  const {price, cost, staff_cost: wage} = sim.econ;
  box.innerHTML = '<h3>打烊后试算：这一天换个安排</h3><p></p><label>只改一项 <select></select></label><fieldset><legend>你预计当天利润会怎样变化？</legend></fieldset><p class="shift-result" aria-live="polite"></p>';
  box.querySelector('p').textContent = day.date + '，实际来了 ' + day.demand + ' 位客人。' + (day.reserved ? '其中散客 ' + (day.demand-day.reserved) + ' 人，团体预约 ' + day.reserved + ' 人。' : '') + '原单备 ' + day.order + ' 杯份，排 ' + day.staff + ' 人。林晓想知道，换一项安排值不值。';
  const menu = box.querySelector('select');
  const alternatives = [
    ['多排一人', day.order, day.staff + 1],
    ['少排一人', day.order, day.staff - 1],
    ['多订 10 杯份原料', day.order + 10, day.staff],
    ['少订 10 杯份原料', day.order - 10, day.staff],
  ].filter(([, order, staff]) => order >= 0 && staff >= 1 && staff <= staffLimit);
  alternatives.forEach(([label], i) => menu.add(new Option(label, i)));
  const result = box.querySelector('.shift-result');
  const buttons = box.querySelector('fieldset');
  menu.onchange = () => { result.textContent = ''; };
  for (const [label, guess] of [['增加', 1], ['不变', 0], ['减少', -1]]) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = label;
    button.onclick = () => {
      const [action, order, staff] = alternatives[menu.selectedIndex];
      const capacity = staff * sim.cap;
      const sold = Math.min(day.demand, order, capacity);
      const profit = sold * price - order * cost - staff * wage;
      const delta = profit - day.profit;
      const verdict = Math.sign(delta) === guess ? '和你的判断一致。' : '再看看成本和实售杯数。';
      const difference = delta === 0 ? '与原单持平' : '比原单' + (delta > 0 ? '多赚 ' : '少赚 ') + Math.abs(delta) + ' 元';
      result.textContent = action + '后，原料够做 ' + order + ' 杯，吧台能做 ' + capacity + ' 杯，实售从 ' + day.sold + ' 杯变为 ' + sold + ' 杯。利润 = ' + sold + ' × ' + price + ' − ' + order + ' × ' + cost + ' − ' + staff + ' × ' + wage + ' = ' + profit + ' 元，' + difference + '。' + verdict;
    };
    buttons.append(button);
  }
  return box;
}
