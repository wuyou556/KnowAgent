import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
from app.utils.llm_parser import KnowledgeParser


SAMPLE = """
作用域:变量能被访问的范围
    1.局部作用域:
        函数作用域:函数内部声明的变量,外部无法访问,函数的参数也是函数内部的局域变量,不同函数无法相互访问,函数执行结束变量清空

        块作用域:js中{}包裹的代码为代码块,内部变量外部可能无法访问(let,const声明会产生块作用域;var不会,所以外部可以访问)
    
    2.全局作用域:<script>标签和.js文件中的变量

    3.作用域链:本质是底层的变量查找机制
        函数执行时:优先查找当前作用域,未找到时会依次逐级向父级作用域查找,直到全局作用域
        //子作用域可以访问父作用域,父作用域不能访问子作用域
    
    4.垃圾回收机制GC: js中内存自动分配和回收
        1.概念:
            内存分配: 声明变量,函数,对象时自动分配内存
            内存使用: 即读写函数,变量等
            内存回收: 使用完毕,垃圾回收器自动回收不再使用的内存

            全局变量一般不会回收(页面关闭时回收)
            局部变量不用时立马自动回收

            内存泄漏:程序分配的内存由于某些原因未释放或无法释放

        2.算法说明:
            栈:操作系统自动分配和释放,例函数的参数,局部变量,栈存放基本数据类型
            堆:一般由程序员释放,未释放则垃圾回收机制回收,堆存放复杂数据类型

            引用计数法(不再使用):看该对象是否有指向他的引用
                跟踪记录引用次数,引用一次记录数加一,减少一次引用减一,次数为零时释放内存
                //若两个对象相互引用,则垃圾回收器不会回收,造成内存泄漏

            标记清除法:将不再使用的对象定义为无法到达的对象
                从根部(js中为全局对象)扫描内存中的对象,能从根部到达的,定义为还在使用,无法到达的对象被标记为不再使用,稍后回收
                //根部无法进入函数内部
    
    5.闭包:一个函数对周围状态的引用捆绑在一起,内存函数访问到外层函数的作用域(内层函数 + 调用的外层函数的变量)
    
    6.变量提升:在var声明的变量中,允许在变量声明前被访问
        //在代码执行前,将当前作用域下的所有var变量提升到当前作用域的最前面(只提升声明,而没有赋值)

函数进阶:
    1.函数提升
        //在代码执行前,将当前作用域下的所有函数声明提升到当前作用域的最前面(只提升声明,而没有调用,故可以正常执行)
        //var fun = functiton(){}  这段只提升声明,而没有赋值,所有无法正常使用

    2.函数参数:
        动态参数(arguments):不确定函数调用时传入的实参数量
            function getSum(){
                console.log(arguments)  //[2,3,4]伪数组
                for(let i = 0;i<arguments.length;i++){
                    s+=arguments[i]
                }
            }
            getSum(2,3,4)

        剩余参数(...arr):不确定函数调用时传入的实参数量,可以确定至少几个参数
            function getSum(a,b, ...arr){
                //至少两个参数赋值给a,b,剩下的给arr
                console.log(arr)  //[4]真数组
            }
            getSum(2,3,4)

    3.箭头函数(es6新增)主要替代原来需要匿名函数的地方
        1.基本语法:
            const fn = (形参,形参) =>{   }
            const fn = x =>{   }  //只有一个形参时可以省略小括号
            const fn = x => console.log(x)  //只有一行代码时可以省略大括号
            const fn = x => x + x  //只有一行时可以省略return
            const fn = (name) => ({uname: name})  //直接返回对象时需要加小括号

        2.箭头函数参数:没有arguments动态参数,但有(...arr)剩余参数
            const Sum = (...arr) =>{ }

        3.箭头函数this:不创建自己的this,沿从自己的作用域链上一层沿用this
            //普通函数this:谁调用,this指向谁

解构赋值:
    1.数组解构:将数组单元值快速批量给一系列变量赋值的简洁语法
        const [max,min,avg] = [100,60,80]

        let a = 1,b = 2;  //立即执行函数后面和数组解构前面必须加分号
        [b,a] = [a,b]  //交换变量

        特殊情况:
        const [max,min] = [100]  //max = 100 ; min = undefined
        const [max=0,min=0] = [100]  //max = 100 ; min = 0

    2.对象解构:将对象的属性和方法快速批量给一系列变量赋值的简洁语法
        const {uname, age} = {uname: 'name', age: '10'}  //变量名和解构对象的名字必须相同
        const {uname: username, age} = {uname: 'name', age: '10'}  //更换变量名



深入面向对象:
    1.创建对象
        1.const obj={
            name: uname
        }

        2.const obj = new Object({name: uname})
        
        3.构造函数:特殊的函数,用来初始化对象
            
    2.实例对象和静态对象
        //实例对象:构造函数创建的对象
        实例成员:实例对象中的属性和方法(细分为实例属性,实例方法)

        //静态成员只能通过构造函数访问,静态方法中this指向构造函数,如Date.now()
        静态成员:构造函数的属性和方法(细分为静态属性,静态方法)

    3.内置构造函数
        1.核心:  表层:const str = 'pink'  ;  底层:const str = new String('pink')  //将简单数据类型包装成引用数据类型,所以可以使用方法

        2.内置构造函数:
            1.Object:静态方法
                Object.keys()  //返回所有属性名
                    console.log(Object.keys(obj))

                Object.value()  //返回所有属性值
                    console.log(Object.value(obj))

                Object.assign()  //对象拷贝
                    // 合并对象
                    const target = { a: 1, b: 2 };
                    const source = { b: 3, c: 4 };
                    const result = Object.assign(target, source);
                    console.log(target);  // { a: 1, b: 3, c: 4 } - 原对象被修改
                    console.log(result);  // { a: 1, b: 3, c: 4 } - 返回target
                    console.log(target === result); // true - 是同一个对象
            
            2.Array:实例方法
                forEach:遍历数组
                    //forEach() 总是返回 undefined,map()返回新数组
                    array.forEach(callback(cur[, index[, array]])[, thisArg])

                filter:过滤数组
                    let newArray = arr.filter(callback(cur, index), thisArg)

                map:迭代数组
                    //返回值为新数组
                    const newArray = array.map(callback(currentValue, index, array), thisArg)
                    callback：每个元素执行的函数
                        currentValue：当前处理的元素
                        index（可选）：当前索引
                        array（可选）：调用 map 的数组本身
                    thisArg（可选）：执行回调时使用的 this 值

                reduce:累计器
                    array.reduce(callback(accumulator, currentValue, index, array), initialValue)
                    callback：执行数组中每个值的函数，包含四个参数：
                        accumulator：累加器，累积回调的返回值；它是上一次调用回调时返回的累积值。
                        currentValue：当前正在处理的数组元素。
                        index（可选）：当前元素的索引。
                        array（可选）：调用 reduce 的数组本身。
                    initialValue（可选）：作为第一次调用 callback 时第一个参数的值。如果没有提供初始值，则将使用数组的第一个元素。
                        //示例
                        return this.fruitList.reduce((count,cur)=>{
                            if(cur.isChecked){
                                return count+=cur.num;
                            }else{
                                return sum
                            }
                        },0)

                join:
                    //将数组所有元素转换成一个字符串,用参数做分割
                    const arr = ['red','blue','green']
                    console.log(arr.join(''))  //redbluegreen

                find:

                every:测试数组中的所有元素是否都满足指定条件。
                    array.every(callback(cur[, index[, array]])[, thisArg])
                    const allPositive = numbers.every(num => num > 0);
                    //返回值:
                        true：如果所有元素都通过测试
                        false：如果有一个元素未通过测试
                    


                some:

                flat()://展开数组
                    const newArray = array.flat([depth])
                    //depth默认为1,Infinity为完全展开
                    //会移除空位 ''
                    //嵌套的非数组保持原样
                    //不修改原数组

                concat:
                    // 合并数组
                    const arr1 = [1, 2];
                    const arr2 = [3, 4];
                    const arr3 = [5, 6];
                    const result = arr1.concat(arr2, arr3);
                    console.log(result); // [1, 2, 3, 4, 5, 6]
                    console.log(arr1);   // [1, 2] - 原数组不变
                    // 合并多个值
                    const mixed = [1, 2].concat(3, 4, [5, 6], 7);
                    console.log(mixed); // [1, 2, 3, 4, 5, 6, 7]
                
                sort:默认情况下，sort() 方法将元素转换为字符串，然后按照它们的 UTF-16 码元值升序排序，这会导致数字排序出现问题，无法使用
                    //直接修改原数组，建议复制数组进行操作
                    自定义排序：
                        const numbers = [25, 5, 100, 3, 20];

                        // 升序排序
                        numbers.sort((a, b) => a - b);
                        console.log(numbers); // [3, 5, 20, 25, 100]

                        // 降序排序
                        numbers.sort((a, b) => b - a);
                        console.log(numbers); // [100, 25, 20, 5, 3]

                splice:删除元素,返回删除的元素,插入或替换元素
                    // 从索引1开始，删除2个元素 ['0' , '3'],remove = [1,2]
                    const removed = fruits.splice(1, 2);
                    // 从索引2开始，删除到末尾  ['0','1'], remove = [2,3,4]
                    const removed = fruits.splice(2);
                    //在索引1处插入，deleteCount设为0表示不删除
                    fruits.splice(1, 0, 'orange');
                    // 在索引1处插入两个元素
                    fruits.splice(1, 0, 'orange', 'grape');
                    // 从索引1开始，删除1个元素，然后插入'kiwi'
                    const removed = fruits.splice(1, 1, 'kiwi');
                    // 从索引1开始，删除2个元素，插入3个新元素
                    const removed = fruits.splice(1, 2, 'kiwi', 'pear', 'peach');
                    // 从倒数第2个位置开始
                    fruits.splice(-2, 1);

                slice:复制元素
                    const str = 'Hello World';
                    console.log(str.slice(6)); // 'World'
                    console.log(str.slice(0, 5)); // 'Hello'
                    console.log(str.slice(-5)); // 'World'
                    console.log(str.slice(6, 11)); // 'World'
                    console.log(str.slice(-5, -1)); // 'Worl'

                reverse:
                findIndex
            
            3.String:实例方法
                length:
                splice:
                split:将字符串分割
                    //separator	分隔符，可以是字符串或正则表达式	可选
                    //limit	限制返回数组的最大长度	可选
                    string.split(separator, limit)

                substring:
                startsWith
                includes
                tpUpperCase
                indexof
                endWith
                replace
                match

            4.Number:实例成员
            //小数计算易出现精度问题,转换成整数运算结束再转换回去
                toFixed()
                    //设置保留小数位数,默认不保留,四舍五入
                    num1.toFixed(2)

编程思想：面向过程，面向对象
    js面向对象：封装性(通过构造函数实现)，继承性，多态性

构造函数:
    1.基础语法:约定命名用大写字母开头,只能用new操作符执行,js中任何函数都能作为构造函数函数使用new创建{}
            function Pig(uname,age){
                this.name = uname
                this.age = age
            }
            const pig = new Pig('pink',6)

    2.存在问题:在构造函数中封装函数,一个构造函数的两个实例对象不相同,存在堆区不同地方,造成内存浪费
                
    3.原型:js中每个构造函数都有prototype属性,指向一个对象(原型对象),构造函数和原型对象中的this都指向实例化对象
        1.prototype属性:为构造函数属性,为原型对象,通过原型分配的函数是所有对象共享的,该对象挂载函数,实例化不会多次创建原型上的函数,节约空间
            Pig.prototype.eat = function(){
            console.log('吃饭')
           }
           const pig = new Pig('peiqi',18)
           pig.eat
        
        2.constructor属性:为原型对象属性,指向该原型对象的构造函数  //prototype:构造函数 -> 原型对象 ; constructor:原型对象 -> 构造函数
            Pig.prototype = {
                constructor: Pig  //".prototype = "操作直接覆盖Pig的prototype,使其constructor属性缺失,不能正确指向构造函数,这里重新赋值,使其正常指向
                eat: function(){
                    console.log('吃饭')
                },
                sleep: function(){
                    console.log('睡觉')
                },
           }
        
        3._proto_属性:为实例对象属性,为对象原型,指向原型对象,只读,使实例对象能够使用原型对象方法(ji非标准属性,[[prototype]] == _proto_ ,两者意义相同,)
            //对象原型指向原型对象,对象原型里面有constructor,指向实例对象的构造函数

        4.构造函数  --包含属性-->      原型对象(prototype)
          构造函数  --new -->          实例对象

          实例对象  --_proto_-->      原型对象(prototype)
          实例对象  --constructor-->  构造函数

          原型对象(prototype)  --constructor-->  构造函数

        5.原型继承:
            //继承全局变量,Man和Woman指向同一个prototype,添加属性时相互影响
            const Person() = {   }

            function Man() = {   }
            Man.prototype = Person
            Man.prototype.constructor = Man

            function Woman() = {   }
            Woman.prototype = Person
            Woman.prototype.constructor = Woman

            //继承构造函数,每次构造对象实例不同(栈中指向堆存储位置不一样),避免影响
            function Person() = {   }

            function Man() = {   }
            Man.prototype = new Person()
            Man.prototype.constructor = Man
        
        6.原型链:是查找规则,提供查找对象属性或方法的规则
            1.构造函数Pig --new--> pig实例对象 -- _proto_ --> Pig.prototype -- _proto_ --> Object.prototype -- _proto_ --> null
            
            2.原型链查找规则:
                访问对象属性或方法 -> 查找自身 -> 通过_proto_查找原型对象 -> Object的原型对象 ->null
            
            3.instanceof:检测某个构造函数的prototype属性是否出现在某个实例对象的原型链上
                pig instanceof Object  //true
                pig instanceof Array   //false
            
深浅拷贝:
    1.基本概念
        浅拷贝：创建一个新对象，这个对象有着原始对象属性值的一份精确拷贝。如果属性是基本类型，拷贝的就是基本类型的值；
                如果属性是引用类型，拷贝的就是内存地址，所以如果其中一个对象改变了这个地址指向的内容，就会影响到另一个对象。

        深拷贝：创建一个新的对象，并递归地拷贝原始对象的所有属性。新对象和原对象完全独立，互不影响。
    
    2.浅拷贝:
        对象
            1.assign实现:
                const Copy = Object.assign({}, original);

            2.展开运算符:
                const Copy = { ...original };
        
        数组
            3.slice实现:
                const Copy = arr.slice();
            
            4.concat实现:
                const Copy = arr.concat();
            
            5.展开运算符:
                const Copy = { ...original };
            
            6.Array.from():
                const Copy = Array.from(arr);
    
    3.深拷贝:
        1.JSON实现:
            const Copy = JSON.parse(JSON.stringify(original));
        
        2.递归实现:
        deepclone(newobj,oldobj){
            for(key in oldobj){
                if(oldobj[k] instanceof Array){
                    newobj[k]=[]  //令newobj[k]为空数组
                    deepclone(newobj[k],oldobj[k])
                }
                else if(oldobj[k] instanceof Object){
                    newobj[k]={}  //令newobj[k]为空对象
                    deepclone(newobj[k],oldobj[k])
                }
                else{
                    newobj[k] = oldobj[k]
                }
            }
        }

        3.js库lodash里cloneDeep函数
            先官网下载,放入文件
            <script src='./lodash.min.js'></script>
            const o = _.cloneDeep(obj)
            
异常处理:
    1.throw抛异常,常搭配Error对象使用,会终端程序
        function fn(x){
            if(!x){
                throw new Error('没有参数传递')  //程序终止执行
            }
        }

    2.try/catch捕获异常,不会中断程序
        function fn(){
            try {
                //可能出错的代码
            }catch(err){
                console.log(err.message)  //err是自己设置的形参,message是固定属性

                <!-- throw new Error('写错了')  //可以搭配throw使用 -->
                <!-- return  //默认不中断,可以加入return中断程序 -->
            }
            finally{
                //不管程序对不对,中断还是不中断,下述代码还是执行
                alert('任然执行')
            }
        }

    3.debugger
        在代码中加上debugger,程序执行到这里中断,类似断点

改变this指向
    obj {
        age: 18
    }
    function fun(x,y){
        console.log(this)
        return x+y
    }

    1.call():调用函数,指定this指定
        fn.call(this指向,参数,参数,...)
        fun.call(obj,1,2)

    2.apply():第二个参数是数组,返回值就是原函数
        fn.apply(this指向,[Array])
        fun.apply(obj,[1,2])

    3.bind():不调用函数,改变函数内部this,返回新函数(原函数改变this指向后的新函数)
        const f = fn.bind(obj)
        f()

防抖:单位时间多次触发事件,只执行最后一次,取消上一次
    //lodash实现
    _.debounce(func,[wait]=t)
    box.addEventListener('mousemove',_.debounce(fn,500))

    //声明定时器,每次调用查找定时器是否存在,存在则清除,再设置定时器,封装要执行的函数
    function fun(fn,t){
        let Timer
        return function(){
            if(Timer){
                clearTimeout(Timer)
            }
            setTimeout(() => {
                fn()
            },t)
        }
    }

节流:单位时间频繁触发事件,只执行一次
    //ladash实现
    _.throttle(func,[wait]=t)
    box.addEventListener('mousemove',_.throttle(fn,500))

    //声明定时器,每次调用查找定时器是否存在,不存在则设置,到时间执行指定函数,再清除定时器
    function(fn,t){
        let timer
        return function(){
            if(!timer){
                timer = setTimeout(() =>{
                    fn()
                    timer = null  //令timer为假,clear无法清除
                },t)
            }
        }
    }

哈希实现：
    Map实现：
      const map = new Map()
      map.set('name', 'Bob');   // 添加键
      map.get('name');  // 获取值
      map.has('name');  // 检查是否存在true或false
      map.size  // 获取大小，返回数字
      map.delete('name');  // 删除
      map.clear();  // 清空

      map.forEach((value, key) => {
        console.log(key, value);
      });
      for (let [key, value] of map) {
        console.log(key, value);
      }
    
    Set实现(去重)
        const set1 = new Set();
        // 从数组创建 Set
        const set2 = new Set([1, 2, 3, 4, 4, 4]);
        console.log(set2); // Set(4) {1, 2, 3, 4}
        // 从字符串创建 Set
        const set3 = new Set('hello');
        console.log(set3); // Set(4) {'h', 'e', 'l', 'o'}

        add(value)  // 添加值
        has(value)  //判断是否存在
        delete(value)  // 删除值
        set.size  // 返回 Set 实例的成员总数
        clear()  // 清空所有值
"""


async def main():
    parser = KnowledgeParser()
    result = await parser.parse_markdown(SAMPLE)

    print(result.model_dump_json(indent=2))          # ✅ 去掉 ensure_ascii


if __name__ == "__main__":
    asyncio.run(main())